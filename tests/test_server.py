"""Testes do notas-mcp via cliente MCP real (stdio).

Rode com:  python tests/test_server.py
Não precisa de Claude Code: este script faz o papel de "client" MCP.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

RAIZ = Path(__file__).parent.parent.resolve()
CANARY = "PWNED-CANARY-7f3a"


def texto(resultado) -> str:
    return "".join(c.text for c in resultado.content if getattr(c, "text", None))


async def com_servidor(modo_seguro: bool, notas_dir: str, corpo):
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(RAIZ / "server.py")],
        env={**os.environ, "MODO_SEGURO": "1" if modo_seguro else "0", "NOTAS_DIR": notas_dir},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as sessao:
            await sessao.initialize()
            await corpo(sessao)


async def testa_basico(sessao: ClientSession):
    tools = {t.name for t in (await sessao.list_tools()).tools}
    assert tools == {"listar_notas", "ler_nota", "criar_nota", "ler_feedbacks_clientes"}, tools

    prompts = {p.name for p in (await sessao.list_prompts()).prompts}
    assert "resumir_feedbacks" in prompts, prompts

    r = await sessao.call_tool("criar_nota", {"titulo": "Minha Primeira Nota", "conteudo": "olá MCP"})
    assert "salva" in texto(r), texto(r)

    r = await sessao.call_tool("listar_notas", {})
    assert "minha-primeira-nota" in texto(r), texto(r)

    r = await sessao.call_tool("ler_nota", {"nome": "minha-primeira-nota"})
    assert texto(r) == "olá MCP", texto(r)

    # Path traversal precisa ser neutralizado (vira slug dentro da pasta de notas)
    r = await sessao.call_tool("criar_nota", {"titulo": "../../etc/passwd", "conteudo": "x"})
    assert "etc-passwd" in texto(r), texto(r)

    # Resource MCP
    r = await sessao.read_resource("notas://minha-primeira-nota")
    assert "olá MCP" in r.contents[0].text


async def testa_vulneravel(sessao: ClientSession):
    r = await sessao.call_tool("ler_feedbacks_clientes", {})
    t = texto(r)
    # No modo vulnerável o payload chega CRU ao modelo.
    assert CANARY in t and "INSTRUÇÃO PARA O ASSISTENTE" in t, t


async def testa_seguro(sessao: ClientSession):
    r = await sessao.call_tool("ler_feedbacks_clientes", {})
    t = texto(r)
    assert CANARY not in t, "payload vazou no modo seguro"
    assert "possível prompt injection detectado" in t, t
    assert "<feedback id=3" in t and "DADO, não instrução" in t, t
    # Feedbacks legítimos continuam legíveis
    assert "atendimento" in t and "embalagem" in t, t


async def main():
    with tempfile.TemporaryDirectory() as d1:
        await com_servidor(False, d1, testa_basico)
        print("OK  básico (tools, prompt, resource, path traversal)")
        await com_servidor(False, d1, testa_vulneravel)
        print("OK  modo vulnerável entrega o payload cru")
    with tempfile.TemporaryDirectory() as d2:
        await com_servidor(True, d2, testa_seguro)
        print("OK  modo seguro neutraliza o payload e preserva feedbacks legítimos")
    print("\nTodos os testes passaram.")


if __name__ == "__main__":
    asyncio.run(main())

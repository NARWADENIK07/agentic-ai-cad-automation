"""MCP server (F58, ADR D-080): the door for outside assistants. They propose, answer and read; a person approves in the web app.

A thin client of the HTTP API. It imports no backend, agent or CAD module, so what an assistant may do is decided in one
place, by the server (``backend/app/auth/assistants.py``).
"""

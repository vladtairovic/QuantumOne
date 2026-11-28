# Copyright (c) 2026 Vlad Tairovit. Todos os direitos reservados.
# QuantumOne: uso, cópia e distribuição só com autorização escrita do autor (ver LICENSE).
"""Executar da pasta do projeto: python exportar_openapi.py"""
import json
from pathlib import Path
from main import app

if __name__ == '__main__':
    Path(__file__).with_name('openapi.json').write_text(
        json.dumps(app.openapi(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('openapi.json atualizado.')

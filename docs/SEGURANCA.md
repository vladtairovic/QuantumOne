# Segurança do QuantumOne

Auditoria de 28/11/2026: leitura de todo o backend, do frontend, dos contêineres e do CI, mais `pip-audit`
(dependências Python) e `npm audit` (dependências JavaScript). Este documento registra o que foi corrigido,
o que já estava protegido e os riscos aceitos.

## Modelo de ameaça

O QuantumOne roda na máquina do usuário, sem contas: a API (`127.0.0.1:8000`) e a interface
(`127.0.0.1:3000`) não ficam expostas à rede. Os riscos reais vêm de três lugares:

1. **Páginas abertas no mesmo navegador**, que conseguem enviar requisições para `127.0.0.1`.
2. **Conteúdo não confiável** processado pelo sistema: código enviado, arquivos de projeto, trechos da
   internet e respostas das LLMs (que podem trazer injeção de prompt).
3. **Dependências e imagens** com vulnerabilidades publicadas.

## O que foi corrigido

| Problema | Gravidade | Correção |
|---|---|---|
| Expressões regulares com custo quadrático na interpretação da entrada (`rag/interpretacao.py`, `quantum/diagnostico.py`): uma mensagem com 30 mil quebras de linha travava a API por 48 s | Média | Os padrões ancorados em início de linha não atravessam mais linhas em branco. Resultado idêntico comprovado contra os padrões antigos em milhares de entradas aleatórias; o pior caso caiu para 0,03 s. Teste: `tests/test_interpretacao_desempenho.py` |
| Upload forjado por outro site: um formulário `multipart/form-data` não passa por CORS, então qualquer página podia indexar documentos na base local | Média | `seguranca_http.py` recusa (403) chamadas que alteram dados quando `Origin` não é local ou `Sec-Fetch-Site` é `cross-site` |
| DNS rebinding: um domínio apontado para `127.0.0.1` fazia a página parecer local e permitia usar a fila de LLMs com a chave do usuário | Média | Mesma verificação de `Origin` (o navegador sempre envia `Origin` em POST) |
| Corpo da requisição sem limite fora de `/qiskit/*`: um JSON de vários GB derrubava a API por falta de memória | Média | Teto por rota antes da leitura: 32 MiB em `/analise`, 1 MiB em `/documents` e 2 MiB nas demais, todos acima do maior pedido legítimo |
| Starlette 0.46.2 (7 avisos publicados, entre eles bloqueio no upload multipart), python-multipart 0.0.20 (6 avisos) e pytest 8.3.5 (1 aviso) | Média | FastAPI 0.165.0, Starlette 1.10.0, python-multipart 0.0.34 e pytest 9.2.0. O `openapi.json` muda em um único campo (o upload passa a ser descrito por `contentMediaType`, forma do OpenAPI 3.1) |
| Sequências ANSI/OSC e caracteres de controle vindos de arquivos ou de respostas da LLM podiam esconder linhas do diff antes de `/aplicar` na CLI | Baixa | `qone_core.para_terminal` mostra esses caracteres como escapes legíveis (`\x1b`, `‮`) no diff, no plano, na resposta, nas fontes e nos avisos |
| Respostas da API sem cabeçalhos de segurança | Baixa | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` e `Referrer-Policy: no-referrer` |
| Content-Security-Policy da interface só limitava molduras | Baixa | CSP que só admite recursos da própria origem (`default-src 'self'`, `connect-src 'self'`, `object-src 'none'`), mais `Cross-Origin-Opener-Policy` e sem o cabeçalho `X-Powered-By` |
| Só o contêiner da API tinha `cap_drop: ALL` e `no-new-privileges` | Baixa | Aplicados também à interface, ao Redis (que agora inicia direto como o usuário `redis`) e ao ChromaDB |
| Ações do CI fixadas por tag, que pode ser movida | Baixa | Fixadas pelo commit (`actions/checkout` v4.4.0, `actions/upload-artifact` v4.6.2), sem gravar o token no checkout |
| Nome de arquivo do usuário gravado no log sem escape | Baixa | O log usa `%r` |
| Pastas de ferramentas locais podiam entrar na imagem de testes | Baixa | `.dockerignore` exclui `.claude`, `.codex`, `.vscode` e `graphify-out` |

## O que já estava protegido

- **Código do usuário nunca é executado.** O Python é interpretado por uma lista fechada de nós da AST
  (`quantum/python_parser.py`): sem `eval`, `exec`, `import` arbitrário, atributos livres ou `pickle`.
  O OpenQASM só aceita `include "qelib1.inc"`, então nenhum arquivo é lido por `include`.
- **Worker isolado do Qiskit**: processo separado, sem a chave NVIDIA no ambiente, com limites de memória,
  CPU, arquivos abertos e escrita em disco, encerrado em caso de tempo esgotado, desconexão ou falha, e com
  uma otimização por vez.
- **Sem SSRF**: a pesquisa na internet usa hosts fixos, sem seguir redirecionamentos. A coleta de
  documentação aceita só HTTPS em hosts e caminhos de uma lista, revalida cada redirecionamento e limita o
  tamanho baixado. Nenhuma URL vinda do usuário ou da LLM é acessada.
- **Sem injeção**: SQLite com parâmetros, identificadores de conversa validados como UUID, Redis com JSON e
  chaves sha256, consultas ao ChromaDB por id e metadados. Comandos externos da CLI usam listas de
  argumentos, nunca shell.
- **Segredos**: a chave NVIDIA fica só no `.env` local, fora do Git e das imagens, e nunca vai para o
  navegador nem para os logs. A CLI bloqueia o envio de arquivos com credenciais aparentes.
- **Interface**: nenhuma renderização de HTML bruto (`dangerouslySetInnerHTML` não é usado). Links externos
  passam por uma lista de esquemas permitidos e usam `rel="noopener noreferrer"`. A restauração de backup é
  validada campo a campo.
- **Contêineres**: API como usuário sem privilégios (uid 10001), `pids_limit`, limites de memória e CPU,
  Redis e ChromaDB numa rede interna sem porta publicada.

## Riscos aceitos

| Risco | Por que foi aceito |
|---|---|
| Leituras (GET) por DNS rebinding diretamente na porta 8000 | Expõem só a saúde da API, os limites do Qiskit e os nomes dos documentos enviados. Conversas e progresso exigem um UUID impossível de adivinhar. Validar o cabeçalho `Host` poderia quebrar acessos legítimos por outros nomes |
| CSP com `'unsafe-inline'` em scripts e estilos | O Next.js injeta scripts de inicialização inline, e React e CodeMirror usam estilos inline. Um nonce exigiria renderização dinâmica de todas as páginas. Não há ponto de injeção de HTML conhecido |
| Sem HSTS | A interface é servida por HTTP em `localhost`, onde o navegador ignora HSTS. Adicione-o se colocar um proxy TLS na frente |
| Imagens base fixadas por tag, não por digest | Fixar o digest exige um processo manual de atualização. As tags usadas são específicas (`python:3.12-slim-bookworm`, `chromadb/chroma:1.5.9`) |
| Contêineres sem sistema de arquivos somente leitura | A API grava no cache de modelos, em `/tmp` e no volume de dados; a mudança exigiria testes de cada caminho de escrita |
| Injeção de prompt por documentos ou páginas da internet | As LLMs não têm ferramentas nem acesso a arquivos: o efeito fica limitado ao texto da resposta. As edições da CLI sempre passam por diff e autorização do usuário |
| `/evaluate` e `/conversations` sem teto de registros | A API é local e de um único usuário; o crescimento é limitado pelo uso |

## Configuração

- `QONE_ORIGENS_PERMITIDAS`: outros nomes ou IPs aceitos no cabeçalho `Origin`, separados por vírgula,
  caso a interface seja aberta por um endereço que não seja `localhost`, `127.0.0.1` ou `::1`.
- Para nada sair da máquina: `QONE_LLM=local` e `QONE_PESQUISA_WEB=0`.

## Como reauditar

```powershell
python -m pip install pip-audit
pip-audit -r requirements.txt -r requirements-testes.txt
```

```powershell
cd frontend; npm audit --omit=dev
```

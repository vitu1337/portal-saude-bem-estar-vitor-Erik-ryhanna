# VitalCore

Reúna as medições em um painel e exporte uma tabela para estudar os dados. Projeto acadêmico com estimativas para adultos. Para a apresentação, use perfis fictícios de adultos e figuras sintéticas.

O painel conta dias distintos pela parte de data de cada registro. A rota GET /historico.csv consulta o titular autenticado e exporta data e três valores numéricos separados por ponto e vírgula. A lista explícita evita incluir fotos e texto livre.

## Execução independente

Use Python 3.12 em um terminal aberto nesta pasta. No Linux, execute

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

No Windows PowerShell, use

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Em um projeto Firebase exclusivo deste grupo, habilite o Firestore em modo nativo. Em instalação nova, use um banco vazio. Em uma instalação existente, preserve os documentos e confira config/bootstrap antes de prosseguir. Mantenha o acesso direto do navegador bloqueado conforme firestore.rules. Crie uma conta de serviço com acesso ao banco. Use a chave JSON em firebase_credentials.json na raiz local ou o JSON completo em uma linha em FIREBASE_CREDENTIALS_JSON, entre aspas simples no .env. Não coloque o arquivo em static. Nunca envie a chave ao repositório.

Preencha SECRET_KEY com uma chave aleatória exclusiva de pelo menos 32 caracteres. Configure ADMIN_SETUP_TOKEN antes de liberar o cadastro. Se ficar vazio, quem se cadastrar primeiro controlará a administração. Para uso local mantenha STORAGE_BACKEND=local e FIREBASE_STORAGE_BUCKET vazio. O backend storage exige um bucket privado configurado e o nome dele em FIREBASE_STORAGE_BUCKET.

Execute `python app.py` para usar a porta local 5002. Se PORT estiver definida no ambiente ou em .env, ela terá prioridade nesse comando. A CLI do Flask tem opção de porta própria. Execute `python -m flask --app app run --port 5002` e abra http://127.0.0.1:5002/ . A calculadora pública funciona sem banco. Para contas e registros, configure o Firebase antes de começar.

## Organização e rotas

- app.py cria o monolito Flask. config/ lê python-dotenv, prepara cookies e inicializa o Firebase Admin SDK sob demanda.
- routes/ registra quatro Blueprints. services/ concentra autenticação, fórmulas, painel, persistência e imagens. utils/ contém decoradores, validações e datas.
- templates/ usa Jinja2 com base.html e header.html. static/ contém estilos, símbolos, JavaScript e Chart.js local. tests/ contém simulação isolada.
- GET / e /sobre apresentam o projeto. POST /calcular devolve as estimativas na página sem gravar.
- /register e /login aceitam GET e POST. /logout usa POST. Werkzeug gera PBKDF2 SHA-256 e verifica o hash. A sessão assinada guarda ID, nome, e-mail e papel, além dos controles técnicos do Flask e CSRF. O servidor relê a conta nas rotas protegidas.
- GET /dashboard reúne resumo, medições, gráfico, metas e fotos. POST /historico/novo exige foto. POST /metas cria objetivos e /metas/<id>/alternar ou /excluir gerencia cada um.
- GET e POST /perfil consultam e alteram o cadastro. Para trocar senha ou e-mail, informe a senha atual. POST /perfil/desativar encerra a sessão e marca ativo como falso.
- /admin/dashboard oferece pesquisa, totais e gestão. Em /admin/usuario/ ficam criação, edição, status e papel. Só o administrador inicial altera permissões e administra outros administradores. Sua conta é protegida.

## Firestore e arquivos

usuarios contém nome, email, senha_hash, idade, sexo, altura, role, ativo, data_cadastro e user_id estável. config/bootstrap identifica o primeiro administrador. emails usa o resumo SHA-256 do e-mail normalizado como chave para reservar o endereço em transação.

historico_medidas liga historico_id e user_id às métricas, periodicidade, observações, data_registro e url_foto. A consulta filtra o titular e ordena em Python, usando microssegundos para desempatar. metas contém meta_id, user_id, título, tipo, valor inicial, alvo, prazo, conclusão e data de criação. Somente metas abertas aparecem no gráfico.

O modo local grava em static/uploads/evolucao/<user_id>/<historico_id>.<ext>. A rota autenticada /midia/ confere o dono. Não exponha static/uploads por servidor de arquivos. Pillow valida e recodifica a foto. O limite de 4 MiB inclui todo o formulário. O modo firestore guarda JPEG reduzido na coleção auxiliar fotos.

## Testes

```sh
python -m compileall -q app.py config routes services utils tests
python -m unittest discover -v
python -m pip install playwright
python -m playwright install chromium
python -m tests.navegador
```

O comando python -m tests.navegador usa Chromium local e um servidor temporário. Os testes injetam FakeDB e gravam figuras artificiais em uma pasta temporária. Não exigem conta Firebase.

Para verificar a sintaxe do JavaScript, execute `node --check static/js/charts.js` e repita para auth.js, admin.js e chart.js. A suíte usa apenas registros simulados. O teste de consultas monta filtros com o SDK e credenciais anônimas, com a leitura interceptada.

## Regras e recuperação de falhas

O painel aceita peso de 20 a 500 kg e metas de peso no mesmo intervalo. O intervalo percentual é de 0 a 100. Aceitam-se vírgula e ponto decimal. A idade deve ser inteira de 18 a 120 anos. As faixas são limites de entrada de uma atividade acadêmica com dados fictícios.

Quando o ponto de partida coincide com o alvo, a meta marca 100% enquanto o último valor disponível coincide com ele. A conclusão manual permanece em 100% até reabertura. O cálculo ignora valores indisponíveis e não reescreve metas anteriores.

Uma resposta 400 pede revisão do formulário. Em 401 confira o acesso, em 403 confira as permissões e em 413 reduza o tamanho do envio. Em 503 confira a configuração do serviço e a conectividade. Se houver falha de comunicação após salvar a foto, consulte o histórico antes de repetir o envio. A imagem fica preservada quando o servidor não consegue confirmar se a gravação ocorreu.

## Implantação

Em Linux, para testar o servidor WSGI nesta porta, pare o servidor de desenvolvimento e execute `gunicorn --bind 127.0.0.1:5002 app:app`. Use uma SECRET_KEY estável em todos os processos. A CLI do Flask também aceita FLASK_RUN_PORT. Em produção, deixe o provedor definir a porta.

Use esta pasta como raiz do serviço web Render. Configure a instalação com `pip install -r requirements.txt` e a inicialização com `gunicorn app:app`, conforme Procfile. Cadastre os segredos no painel do provedor. Configure também ADMIN_SETUP_TOKEN para o cadastro inicial em produção. Para evitar perda de fotos em disco efêmero, selecione STORAGE_BACKEND=firestore ou um bucket privado. Em Vercel use vercel.json com armazenamento externo. Não inclua uploads, .env ou JSON privado no pacote. Confira HTTPS, primeiro cadastro, acesso restrito às fotos e persistência após reinício antes de divulgar a URL. Revise cotas e limite tentativas de login no provedor.

## Créditos

Atividade Prática Portal Saúde & Bem-Estar (atividade.pdf). Aurora Saúde em trabalho.zip forneceu a base adaptada dos serviços, rotas, validações, formulários, scripts, avatar e testes. Fórmulas e faixas seguem o material didático. Interface, módulos específicos e testes adicionais desenvolvidos com Codex. Chart.js 4.4.7 sob licença MIT em static/js/LICENSE.md. Consulte [Flask](https://flask.palletsprojects.com/), [Firebase Admin](https://firebase.google.com/docs/admin/setup) e [Chart.js](https://www.chartjs.org/).

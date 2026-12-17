# Laboratório de VitalCore

## Siga uma medição

1. Abra templates/medicao.html. Localize multipart/form-data, o token CSRF e os nomes usados para o peso e o arquivo.
2. Em routes/user_routes.py, siga historico_novo. O decorador lê o ID da sessão e confirma a conta ativa no banco. Explique por que aceitar um ID enviado pelo formulário quebraria o isolamento.
3. Em services/saude_service.py, refaça o exemplo fictício dos testes com 70 kg, 1,75 m, 30 anos e sexo 1. O IMC é 70 dividido por 1,75 ao quadrado. Use o valor completo em 1,20 × IMC + 0,23 × idade − 10,8 × sexo − 5,4. Compare 22,86 e 18,13% com tests/test_saude.py. As faixas servem à atividade para adultos.
4. Confira como storage_service valida a imagem e tracking_service cria o documento. Provoque uma falha simulada de gravação e confira a remoção da imagem órfã.
5. Veja como dados_grafico envia valores por tojson. Compare os dois eixos em static/js/charts.js. Feche uma meta e explique por que a linha desaparece.

## Escolha de interface

O painel conta dias distintos pela parte de data de cada registro. A rota GET /historico.csv consulta o titular autenticado e exporta data e três valores numéricos separados por ponto e vírgula. A lista explícita evita incluir fotos e texto livre.

**Exercício do grupo** — Acrescente a altura ao CSV e teste a ordem dos cabeçalhos e o isolamento entre contas.

## Segurança e apresentação

- Explique o que ocorre quando duas contas tentam se cadastrar primeiro. Compare a transação real com o bloqueio de tests/fake_firestore.py.
- Simule dois usuários. Confira a diferença entre sessão ausente, acesso ao painel administrativo sem permissão e desativação lógica. Discuta por que a assinatura do cookie não torna seu conteúdo secreto.
- Mude o contraste em static/css/style.css, confira foco por teclado e repita os testes de navegador.
- Preencha templates/sobre.html com nomes e contribuições efetivamente realizadas. Registre uma alteração, seu teste e o resultado por integrante. Preserve os créditos da base e da assistência automatizada.

## Revisão de falhas

1. Em tests/test_auditoria.py, compare os testes de JSON inválido e de indisponibilidade. Explique a diferença entre erro de autenticação da pessoa e erro de configuração da aplicação.
2. Siga a sequência de preparação, gravação e compensação em routes/user_routes.py. Compare o caso em que o documento existe com o caso de leitura inconclusiva. Em ambos a imagem deve ser preservada.
3. Teste uma meta com valor inicial igual ao alvo, altere a última medição fictícia e reabra a meta. Verifique que o documento original não é reescrito pelo cálculo.
4. Localize a porta padrão em config/settings.py e compare python app.py com a opção --port do comando flask run.

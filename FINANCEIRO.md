# QRdoBR v4: fluxo financeiro de demonstração

O checkout pode calcular o valor de uma visita ativa. A tarifa fixa do ambiente
vem de `QRDOBR_DEMO_TARIFF_CENTS` (padrão: 1200). Ao calcular, o valor fica
gravado na visita. O visitante vê o valor na mesma tela que mostra o ticket. O
operador registra o meio usado fora do QRdoBR (Pix, cartão ou dinheiro). O app
não inicia, rastreia ou confirma a liquidação bancária desses meios.

Confirmar o recebimento exige o valor já calculado. O registro do
recebimento, o fechamento da visita, o comprovante e o histórico são
confirmados na mesma transação SQLite. Uma visita com cobrança aberta não
pode sair pelo fluxo sem financeiro. O caixa da sessão exibe o total
pendente, o total recebido e o número de recebimentos. Não é conciliação
bancária nem emissão fiscal. Somente dados fictícios.

`tests/browser_finance.py` executa o fluxo com dois perfis móveis isolados.
O ensaio decodifica o QR renderizado e abre a URL resultante no navegador
móvel; não alega uso de câmera física. Dependências opcionais de teste:
Playwright, Chromium, Pillow e zxing-cpp. Para gravar, use
`QRDOBR_RECORD=/caminho/das-gravacoes` com Playwright FFmpeg instalado e as
subpastas `operator` e `customer` disponíveis.

O operador pode iniciar o checkout pela câmera, lendo o ticket na tela do cliente. O teste de navegador alimenta uma câmera virtual com a imagem efetiva do QR e verifica o código realmente decodificado pelo app, o valor e os resultados nos dois perfis.

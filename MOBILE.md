# QRdoBR v3 | Jornada no mesmo celular

## Fluxo demonstrado

1. O QR de entrada abre o site no navegador, sem instalação nem cadastro.
2. O visitante solicita entrada e vê que a confirmação está pendente.
3. O operador confirma no painel. O QR do ticket aparece automaticamente na tela que o visitante já tem aberta.
4. Abrir novamente o QR de entrada no mesmo perfil retoma a visita. O identificador e o ticket permanecem iguais.
5. Ao confirmar a saída, a tela móvel mostra o encerramento da mesma visita.

O estacionamento assistido e o check-in de evento continuam disponíveis. O QRdoBR não confirma pagamentos nem replica o inventário de tickets físicos do ParkingCode.

## Evidência

- 11 testes Python, incluindo simultaneidade, isolamento por perfil e contexto, reinício, substituição de ticket e trilha de eventos.
- 3 ensaios em Chromium, incluindo um perfil móvel isolado e decodificação, a partir da imagem exibida, dos QRs de entrada e saída. O QR do ticket no cliente não é copiado do painel.
- Vídeo narrado em português brasileiro, montado com capturas do ensaio.
- Não foi usada a câmera física de um telefone. Para validar essa última etapa, rode uma instância de teste acessível por HTTPS, abra o painel em outro dispositivo e repita os passos acima com a câmera nativa.

O acesso de reabertura é do mesmo navegador, com cookie preservado. O demo não depende de conta de cliente. Mantenha SQLite e o arquivo privado de chave no mesmo backup.

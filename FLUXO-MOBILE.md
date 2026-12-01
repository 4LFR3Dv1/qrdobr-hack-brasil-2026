# v6: retirada imediata, veículo e saída
- A abertura do QR fixo em um navegador sem visita emite o ticket e grava o histórico
  na mesma transação, sem intervenção do operador. Repetir a leitura durante uma
  visita retorna o mesmo ticket. Uma visita encerrada exige uma ação explícita para
  iniciar outra.
- O operador registra placa, modelo, cor e a foto capturada ou selecionada no celular.
  O navegador redimensiona e recodifica a imagem em JPEG antes de enviar. A foto
  e os dados aparecem no navegador vinculado àquela visita; não são devolvidos
  na consulta pública pelo QR da credencial.
- O operador só usa o leitor de QR na saída. O controle de demonstração registra
  o recebimento externo e encerra a visita, sem processamento bancário.
- A gravação usa dois navegadores emulados e um arquivo ilustrativo para a foto
  do carro. Para a saída, a câmera virtual mostra o QR real da tela do cliente
  ao decodificador. Não foi usada a câmera nativa de um iPhone físico.
- Use apenas dados fictícios neste ambiente.

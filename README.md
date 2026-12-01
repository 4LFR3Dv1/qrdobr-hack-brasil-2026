# QRdoBR

MVP independente do SNELabs para o Hack Brasil 2026, na trilha **Logística & automação**. Usa QR Codes como credenciais para operações presenciais: estacionamento e check-in em eventos gratuitos. O ParkingCode é uma referência de produto anterior; este repositório não inclui seu código, histórico, dados ou mídia.

## Rodar com Docker

```bash
docker build -t qrdobr .
docker run --rm -p 127.0.0.1:8080:8080 qrdobr
```

Abra http://127.0.0.1:8080 e clique em **Iniciar demonstração**. Para preservar dados entre contêineres, monte um volume gravável pelo UID 10001 em `/app/var` (volume Docker inicializado ou bind mount com permissões adequadas).

### Sem contêiner (Debian/Ubuntu)

Instale Python 3.12+ e o pacote de sistema `libqrencode4`, então execute `python3 app.py`. Sem dependências Python externas em produção. A conexão local padrão é `127.0.0.1:8080`. A biblioteca [libqrencode](https://github.com/fukuchi/libqrencode) (LGPL-2.1-or-later) é vinculada dinamicamente; nenhum código dela foi copiado.

## Testar a demo

1. **Estacionamento mobile-first:** o cliente escaneia o QR fixo e recebe o ticket imediatamente, sem cadastro, botão ou confirmação do operador. Em outro perfil, o mesmo ticket aparece em branco no painel. O operador preenche placa, modelo, cor e foto. O cliente vê os dados no mesmo ticket. Na saída, o operador lê o QR do cliente e encerra a visita. Abrir o QR fixo novamente durante uma visita retoma aquela visita.
2. **Evento gratuito:** emita uma credencial de teste, use-a para confirmar o check-in e repita a confirmação. A segunda tentativa é recusada e o histórico continua com um único check-in.
3. É possível escanear o QR com a câmera nativa do telefone ou abrir/copiar seu link. A estação operadora pode colar o link ou o código. Em localhost, um segundo dispositivo não consegue abrir `127.0.0.1` de outra máquina; use a mesma máquina com contextos diferentes ou um deploy HTTPS.

## Controle financeiro de demonstração
No painel do estacionamento, use **Ir para a saída**, toque em **Ler QR do cliente** e aponte a câmera para o ticket. A leitura calcula a saída, sem copiar ou digitar link. A alternativa manual fica recolhida. O cliente vê o valor no navegador. O operador escolhe o meio usado fora do QRdoBR e registra o recebimento. O caixa é atualizado e o cliente vê o comprovante. Não há cobrança no app nem integração bancária. Veja [FINANCEIRO.md](FINANCEIRO.md).

## Publicar uma demo isolada

Use uma instância única com volume persistente para SQLite e HTTPS no provedor. Configure `HOST=0.0.0.0`, `PORT` conforme a plataforma, `QRDOBR_DB` em um volume gravável e `QRDOBR_ORIGIN=https://SEU-DOMINIO` exatamente como o navegador vê, sem caminho. Use `GET /health` para o health check. Sem serviço externo de identidade. O primeiro boot gera um arquivo privado de chave ao lado do SQLite. Preserve ambos no volume, também em restaurações. Use `QRDOBR_GUEST_KEY_FILE` apenas se precisar definir outro caminho persistente e gravável. Não publique o arquivo de chave. Verifique, deslogado do provedor, o painel, o acesso a links da mesma origem e o fluxo em dois navegadores.

## Arquitetura e limites

Veja [Arquitetura v2](ARQUITETURA.md) para fronteiras, comandos, recibos, migrações, provas e limites. Não use esta demonstração para dados pessoais, pagamentos ou controle físico de acesso.

## Testes

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

Para o ensaio opcional de navegador, instale o Playwright e um Chromium compatível. Inicie o servidor e execute `QRDOBR_TEST_BASE=http://127.0.0.1:8080 CHROMIUM=/caminho/chromium python3 tests/browser_demo.py`. O ensaio usa dois perfis separados, um em viewport móvel.

Para simular a perda de uma resposta depois da gravação, execute também `CHROMIUM=/caminho/chromium python3 tests/browser_retry.py` com o servidor ativo. A porta padrão dos testes de navegador é 8077; use `QRDOBR_TEST_BASE` para apontá-los a outra porta.

### Prova da jornada no celular

Com o servidor ativo e Chromium disponível, instale também Pillow e zxing-cpp e execute `python3 tests/browser_mobile.py`. O ensaio decodifica os QRs renderizados, usa um perfil móvel isolado do operador e verifica espera, retomada, ticket automático e saída. Isso não substitui um ensaio com a câmera física de um telefone e um endereço HTTPS acessível por ele.

A leitura do QR usa a câmera traseira preferencialmente, em HTTPS (ou localhost), e processa os quadros no próprio navegador. A biblioteca jsQR 1.4.0 é distribuída com sua licença Apache 2.0 em `static/`. O ensaio `tests/browser_finance.py` usa a imagem do ticket efetivamente renderizada no cliente como entrada de uma câmera virtual; não testa a ótica de um iPhone físico.

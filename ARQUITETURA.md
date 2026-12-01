# QRdoBR · arquitetura v2

**Decisão:** monólito modular, com uma única autoridade sobre cada estado e confirmações síncronas. Separar processos, adotar filas ou migrar para PostgreSQL agora não resolveria a ambiguidade de uma confirmação perdida. Essas escolhas ficam para quando houver requisitos de operação que as justifiquem.

## Fronteiras

| Componente | Responsabilidade | Não faz |
|---|---|---|
| `qrdo/domain.py` | Protocolos próprios de estacionamento e evento: estados, transições válidas, efeitos permitidos | Não lê HTTP, banco, relógio ou identidade |
| `qrdo/application.py` | Autoriza o ator, seleciona a política, executa o comando e devolve recibo ou consulta | Não contém SQL nem manipula cookies ou HTML |
| `qrdo/sqlite_store.py` | Persistência, projeções de leitura, transações e migrações | Não determina quais mudanças são permitidas no negócio |
| `qrdo/http_adapter.py`, `qrdo/qr_adapter.py` | Transporte, cookies, formatos, respostas HTTP e desenho do QR | Não confirmam operações por conta própria |
| `static/` | Projeta sessões, estados, histórico e resultados que o servidor confirmou | Não deduz sucesso de clique, timeout ou estado local |

```text
Interface ── HTTP ──► Aplicação ──► Política de estacionamento / evento
                          │
                          └── mesma transação ──► sessão + credencial + histórico + recibo
                                      ▲
                                    SQLite
```

O identificador de uma operação sobrevive à troca de QR. Cada evento confirmado carrega a revisão da operação. O QR público abre o contexto; o QR individual tem finalidade distinta e não concede autoridade de operador. Cada operação e consulta do operador está vinculada ao ambiente da sessão. A consulta por credencial não escreve.

## Comandos, recuperação e concorrência

- Cada comando de escrita emitido pela interface tem uma chave de idempotência. O banco guarda resultado e impressão digital do pedido, por sessão e escopo. Mesma chave e mesmo pedido recuperam o resultado; mudar o pedido com a mesma chave gera conflito.
- Se o navegador perder a resposta após a gravação, a interface sinaliza resultado não confirmado. A chave é mantida na aba, inclusive após recarregar (em contextos com Web Crypto e armazenamento disponível), para a próxima tentativa idêntica. Ela não guarda o token da credencial no armazenamento da aba.
- Emissão repetida recupera a mesma credencial: o código original é rederivado via HMAC com a chave da sessão de operador, o escopo do comando e sua impressão digital. O recibo não contém o código; o banco contém apenas o hash. Recuperar um recibo antigo não reativa credencial substituída.
- Versões impedem que dois comandos distintos, baseados na mesma revisão, substituam o mesmo ticket sucessivamente sem revisão. A transação serializa escritas e o banco também verifica a revisão no `UPDATE`. Para clientes legados, o cabeçalho de idempotência e a revisão esperada continuam opcionais; a interface os envia nos fluxos aplicáveis. O check-in só transita de emitido para confirmado, mesmo sem essas opções.
- Mutação, alteração de credencial, evento e recibo gravam ou falham juntos. Se a mutação foi confirmada mas a consulta do histórico falhar, a interface mostra o resultado retornado e indica que o histórico precisa de atualização.

## Provas desta revisão

- Dez testes unitários/HTTP: regras distintas, rotação, 20 confirmações concorrentes com uma admissão, isolamento, persistência, repetição após reinício, conflito de chave e revisão, preservação de dados antigos e rollback quando o recibo falha.
- Dois ensaios Chromium: estacionamento/evento em perfis separados com viewport móvel, e resposta descartada depois de gravação com recarga seguida de repetição sem nova emissão.
- Dockerfile preparado para migrar ao iniciar, mas esta revisão foi executada localmente, sem build de imagem, teste em celular físico ou hospedagem pública.

## Referência de método

O mapa de protocolos e o contrato de superfície do Creact orientaram três decisões: declarar donos de estado, separar tentativa de efeito confirmado e mostrar apenas fatos gravados. O QRdoBR tem implementação própria e não depende do Creact nem do ParkingCode em execução. Nenhum código desses projetos foi copiado.

## Limites

O ambiente de demonstração não é infraestrutura de controle de acesso em produção: não tem prova de identidade do portador, conta durável de operadores nem histórico de recusas como auditoria de segurança. Os ambientes expiram em 24 horas. Hospedagem, backups, retenção, autenticação real e escala horizontal exigem decisões e testes separados.

## v3: continuidade da visita no navegador

- `POST /api/visita` valida o contexto e usa um cookie opaco e separado do operador (`HttpOnly`, `SameSite=Lax`, `Secure` com origem HTTPS). A tabela `guest_visits` guarda apenas o digest, por contexto, ligado a uma visita. Nenhuma informação de outra visita é listada.
- `POST /api/pedir` exige esse vínculo de navegador, serializa solicitação e associação na mesma transação e retoma visita pendente ou ativa, inclusive com chaves de comando diferentes. Uma visita nova depois da saída exige ação explícita.
- O operador continua dono da confirmação e da revisão. O QR vigente de uma visita móvel deriva de HMAC com chave persistente fora do SQLite e da revisão de emissão. O SQLite e os recibos não guardam o ticket em texto puro. Revogação e troca continuam atômicas. O visitante recebe o QR apenas enquanto a visita está ativa e mediante o seu cookie.
- O navegador consulta o estado periodicamente enquanto aguarda ou está ativo e ao voltar à página. Após sair, mostra a mesma visita encerrada sem expor um QR de saída reutilizável. A perda do cookie (ou troca de navegador) não transfere automaticamente a visita para outro perfil.

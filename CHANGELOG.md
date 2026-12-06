# Changelog — Easy Game Translator v4

Todas as mudanças das versões 4.x. Datas no formato AAAA-MM-DD.

## 4.2 — 2026-12-06 (versão segura / estável "4.2")

> ✅ **Versão estável.** É a 4.1 beta 5 aprovada nos testes, **sem nenhuma mudança de função**: reúne tudo o que foi testado nas pré-versões
> 4.1 beta 1 a 5 (OCR que se configura sozinho com detecção real dos motores e RapidOCR embutido, janela Sobre renovada, modo compacto
> lateral com botões de região, modo correção, Scripts de OCR e melhorias nos Scripts, correções de robustez e 20 idiomas).
> As versões anteriores (4.0.9, 4.0.6 e as betas 4.1) continuam disponíveis em Releases e nos seus branches.

- O nome da versão passa a ser **4.2** (interface, nomes dos arquivos, branch `4.2`, `stable-4.2` e tag `v4.2`). Internamente o número
  continua no padrão semver **4.2.0** (`package.json`, pacote `.deb`, propriedades do instalador do Windows).
- Os selos "beta" foram retirados da interface: o seletor "Meu script" da aba OCR e o aviso "em teste na 4.1 beta" (removido nos 20 idiomas).
- Os nomes dos arquivos gerados dizem `4.2` (`EasyGameTranslator-4.2-setup.exe`, `-portable.exe`, `-x86_64.AppImage`, `-amd64.deb`).
- README atualizado: 4.2 como versão estável atual, novidades desde a 4.0.9 e como voltar para as versões anteriores.

## 4.1.0-beta.5 — 2026-12-04 (pré-lançamento "4.1 beta 5")

> Versão **em teste**. A versão estável (segura) continua sendo a **4.0.9**. Nada do que já existia mudou de jeito de usar.

- **Modo correção ("ajuste fino")**: um **lápis** no canto do bloco do texto capturado (Original) transforma o bloco num campo
  editável, com **borda âmbar** e o selo **"Modo correção"** (a imagem capturada continua à vista no canal único).
  - Enquanto está ligado a captura, o OCR e a tradução automática **ficam pausados** no backend (traduções que já estavam a
    caminho são descartadas) e a tela ignora qualquer texto automático: **o texto editado nunca é trocado**.
  - **Traduzir** (botão ou **Ctrl+Enter**) usa o **mesmo caminho** da tradução automática: regras de substituição → junção de
    linhas e detecção do idioma → fila de tradutores / IA (com glossário e cache) ou o modo Scripts. O resultado aparece na
    área de tradução e vai para o **histórico**. O "Traduzir agora" (F6/atalho global) no modo correção traduz o texto corrigido.
  - **Canal duplo**: cada bloco tem o seu lápis, mas o modo vale para os **dois canais**; Traduzir traduz A e B mantendo o
    mapeamento (no modo Scripts, A+B numa chamada só, como sempre).
  - Sair: lápis de novo, **Esc** ou **Voltar ao automático** — a captura volta e relê a tela na hora.
  - **Nunca fica preso**: Iniciar, carregar perfil, trocar de canal (único ↔ duplo) ou de região, abrir o modo compacto e
    reiniciar o backend (o estado só existe na memória) voltam ao automático, com um aviso. **Parar** mantém o modo (com tudo
    parado ainda dá para corrigir e traduzir).
  - Enquanto o campo tem o foco os **atalhos globais** ficam suspensos e os atalhos do app (F5/F6/Ctrl+,) não disparam; voltam
    quando o campo perde o foco, a janela perde o foco ou o modo compacto abre.
  - API local nova: `POST /api/correction` e `POST /api/correction/translate` (com o token, só em 127.0.0.1; até 5000
    caracteres por canal). Textos novos nos 20 idiomas (`corr.*`).
- Testes novos: `backend/tests/test_beta5_correction.py` (pausa do pipeline, descarte de traduções a caminho, saídas
  automáticas, mapeamento A/B, modo Scripts, glossário/substituições, histórico, API) e `scripts/e2e/beta5.cjs`.

## 4.1.0-beta.4 — 2026-12-02 (pré-lançamento "4.1 beta 4")

> Versão **em teste**. A versão estável (segura) continua sendo a **4.0.9**. Nada do que já existia mudou de jeito de usar.

- **Modo compacto: botões de selecionar região** ao lado do Iniciar/Parar. No **canal único** há um botão quadradinho com o
  ícone de captura; no **canal duplo** há dois, **A** e **B**, cada um selecionando a região do seu canal. Todos os botões que já
  existiam no painel (Iniciar/Parar, trocar de lado, olho) continuam. Os botões acompanham a troca de modo ao vivo e mostram uma
  bolinha verde quando o canal já tem região. Cada botão chama a **mesma** seleção da tela principal.
  - Durante a seleção o painel compacto (que fica sempre no topo) **sai da frente** para o seletor aparecer por cima de tudo, e
    **volta no mesmo lugar** quando a região é escolhida ou cancelada (Esc), sem roubar o foco do jogo.
  - Dicas (tooltip) e `aria-label` novos nos 20 idiomas (`compact.region`, `compact.region_a`, `compact.region_b`).
- **Correção do "fantasma" da aba ao expandir**: a janela do painel é transparente e cresce *antes* da animação; nesse instante o
  sistema podia mostrar, por uma fração de segundo, o quadro antigo (a aba pequena) no canto errado da janela maior. Agora a aba
  fica invisível (já pintada assim) antes de a janela crescer e só reaparece, no lugar certo, quando o painel começa a deslizar.
  (Não foi possível reproduzir o efeito do compositor no ambiente de teste Linux/Xvfb; a causa foi identificada pela análise da
  sequência de eventos e a ordem nova foi verificada por teste.)
- Testes novos: `scripts/e2e/beta4.cjs` (botões de região, seletor por cima e painel de volta, A/B, troca de modo ao vivo,
  sequência anti-fantasma).

## 4.1.0-beta.3 — 2026-12-02 (pré-lançamento "4.1 beta 3")

> Versão **em teste**. A versão estável (segura) continua sendo a **4.0.9**. Nada do que já existia mudou de jeito de usar:
> Scripts, Scripts de OCR, fila de tradutores, IA, canal duplo, Box Mode e idiomas continuam iguais.

- **OCR sem configuração no primeiro uso**:
  - A detecção dos motores é **real** em todo lugar (aba OCR, barra de opções, escolha automática e pipeline): o Tesseract só
    conta como instalado se a biblioteca **e** o executável existirem.
  - A lista da aba OCR (e o seletor da barra de opções) mostra **primeiro os motores instalados**; os outros continuam na lista
    com o selo "não instalado" e a dica de instalação.
  - Se o motor do perfil não estiver utilizável (PC novo sem Tesseract, Tesseract desinstalado, perfil antigo), o perfil passa
    **sozinho** para o primeiro motor que funciona e isso é **salvo** — a interface mostra o motor que realmente lê (aba OCR,
    "Lendo com", barra de status). A escolha do usuário por um motor que funciona nunca é trocada, o script de OCR não é
    tocado, e com o Tesseract instalado ele continua sendo o padrão. "Reverificar" e mudar o caminho do Tesseract também conferem.
  - Clicar num motor não instalado mostra um aviso ("… não está instalado neste PC", indicando Opções › Atualizações) e o app
    continua com o motor que lê. O pedido fica anotado: o gerenciador de componentes mostra o motor como "faltando" e, assim
    que ele for instalado (ou ao abrir a aba OCR / Reverificar), o app passa a usar o motor pedido sozinho.
  - A aba OCR confere de novo o que está instalado sempre que é aberta.
- **Modo compacto lateral** (novo, estilo ShadowPlay): botão do **olho** ao lado do tamanho/tipo da fonte. A janela principal é
  escondida (sem mudar de tamanho) e aparece um painel estreito, sempre no topo, encostado na borda direita da área de trabalho,
  com o texto capturado (pequeno) e a tradução, um embaixo do outro (A e B empilhados no canal duplo). A **aba com a seta**
  recolhe o painel até sobrar só a aba e abre de novo, com animação suave (sem animação com movimento reduzido). No topo:
  Iniciar/Parar, trocar de lado e o olho para voltar ao normal (a janela volta no tamanho e lugar de antes; clicar no ícone da
  bandeja também volta). Arrastar pelo topo muda a altura e encaixa na borda mais próxima. Lado, altura e "recolhido" ficam
  salvos em `compact-state.json`. A captura continua rodando. No Windows o painel fica fora de prints/gravações como o Box Mode.
- **Janela Ajuda/Sobre renovada**: título "Easy Game Translator" e versão centralizados no topo; imagem da Nina e botões de link
  com **borda RGB animada** que muda de cor (estática com movimento reduzido); botões escuros com letras brancas em negrito na
  fonte "Agency FB" quando existir no PC, com reservas seguras (Bahnschrift, Arial Narrow, Roboto Condensed, Segoe UI…).
  Nenhuma fonte nova é embutida. Os botões quebram a linha em idiomas com textos longos em vez de sair da janela.
- Textos novos traduzidos nos 20 idiomas. Testes novos: `tests/test_beta3_ocr_default.py` (backend), `npm run test:compact`
  (geometria do painel) e `scripts/e2e/beta3.cjs` (E2E com screenshots).

## 4.1.0-beta.2 — 2026-12-02 (pré-lançamento "4.1 beta 2")

> Versão **em teste**, só com correções (nenhuma função nova, nada mudou no jeito de usar). A versão estável (segura)
> continua sendo a **4.0.9**. Correções vindas de um teste de QA que simulou um usuário leigo procurando falhas
> (IDs `EGT-xxx` do relatório).

- **O app abre mesmo com arquivos danificados** (EGT-001, 002, 004, 005, 019, 022):
  - `settings.json` com uma seção de tipo errado (ex.: `"box": null`) não derruba mais o app; só aquela seção volta ao padrão.
  - Um valor inválido (ex.: `"stable_ms": "abc"`) volta ao padrão **sozinho** — antes apagava todas as configurações, inclusive
    as chaves de API cifradas e a aprovação dos scripts, e o arquivo era regravado na hora.
  - Arquivos salvos com BOM (Bloco de Notas) ou em UTF-16 são lidos normalmente.
  - Arquivo ilegível (`settings.json`, `glossary.json`) não é mais apagado calado: o original fica guardado ao lado como
    `<nome>.bad-AAAAMMDD-HHMMSS` (só as 3 cópias mais novas; "Remover chave" também apaga essas cópias) e a interface avisa.
  - Banco `egt.sqlite3` corrompido (ou uma pasta no lugar dele) é guardado como `.bad-<data>` e recriado (só tem cache e
    histórico); se nem isso der, o app usa um banco temporário em memória em vez de não abrir.
  - Uma regra ruim no glossário é ignorada sozinha (antes sumia o glossário inteiro); um arquivo chamado `profiles` no lugar
    da pasta não impede mais a abertura.
  - Gravação atômica (arquivo temporário + troca) no glossário, nos perfis e na sessão.
- **Verificação automática respeita o que você desligou**: um tradutor desligado por você não é religado (nem testado) na
  intro. Ao atualizar, os tradutores **pagos** (com chave) que estavam desligados contam como desligados por você; os grátis
  continuam podendo ser ligados pela verificação. Ligar de novo um tradutor volta a valer a verificação. Novo endpoint
  `POST /api/translation/toggle`.
- **Sessão salva logo depois de cada mudança** (EGT-012): região, idiomas e motor são salvos ~1 s depois de mudar, não só ao
  fechar — queda do app, antivírus ou desligar o PC não fazem mais perder a região.
- **Perfis** (EGT-010, 011): o perfil é achado pelo nome guardado dentro do arquivo — "Jogo 1" e "Jogo_1" (ou "🎮" e "🔥")
  não viram mais o mesmo arquivo, excluir um não apaga o outro, um perfil chamado `_last_session` não sobrescreve a sessão,
  nomes reservados do Windows (`CON`, `NUL`, `COM1`…) funcionam. Salvar com o nome de outro perfil existente pede confirmação.
- **Scripts** (tradução e OCR):
  - O tempo limite vale mesmo quando o script não lê a entrada (imagem grande em base64) (EGT-008).
  - A resposta não se perde se o script deixar um processo filho rodando (EGT-007).
  - Saída que começa com `{"` e não é JSON válido vira erro claro (antes o JSON quebrado virava o "texto"); texto puro que
    começa com `{` — ex.: `{player} venceu` — continua sendo texto (EGT-023).
  - Reaprovar um script logo depois de editar não mostra mais "arquivo alterado" por engano (EGT-006).
  - Caracteres de controle e de inversão de direção (U+202A–202E, U+2066–2069) são removidos da saída; ZWJ/ZWNJ/LRM/RLM ficam
    (árabe, hebraico e escritas índicas usam) (EGT-037).
- **MyMemory** (continua o 1º da fila): uma memória humana de **outra frase** (ex.: "…lazy dog" para "…lazy") é recusada e a
  fila passa ao próximo tradutor, sem deixar o MyMemory "em espera" (EGT-015).
- **Mensagens**: o diálogo de erro fatal mostra um título traduzido (antes `error.backend_title`) (EGT-020); "Reiniciar backend"
  que falha agora mostra o motivo; o ⚠ não aparece mais duplicado em "não foi possível traduzir" (EGT-025).
- `check:links --online`: 404 em links do próprio repositório agora conta como link quebrado (o repositório é público) (EGT-040).
- **Build**: os ícones do instalador saíram de `build/` para `buildres/` (`directories.buildResources`).
- 6 textos novos nos 20 idiomas. 71 testes novos do backend (`tests/test_beta2_fixes.py`).
- Branches: a partir desta versão cada versão publicada tem um branch com o **mesmo nome do número da versão**
  (`4.1.0-beta.1`, `4.1.0-beta.2`…); `stable-x.y.z` continuam sendo as versões seguras aprovadas.

## 4.1.0-beta.1 — 2026-11-15 (pré-lançamento "4.1 beta")

> Versão **em teste**. A versão estável (segura) continua sendo a **4.0.9**.

- **Scripts de OCR** (Opções › OCR › **Quem lê o texto da tela** → **Meu script**): use o **seu próprio código** para ler o texto
  da imagem capturada no lugar dos motores de OCR do app. Só um fica ativo (motores do app × script); a escolha de motor do
  perfil é guardada e volta ao desligar o script. Independente da tradução (tradutores, IA ou script de tradução — os dois
  scripts podem ser usados juntos).
  - **Mesmas entradas e saídas dos OCRs padrão**: o app captura, faz a **miniatura** (como sempre, a partir da captura
    original), pré-processa e passa ao script **a imagem pré-processada (`path`) e a original (`raw_path`)** como PNG numa
    pasta temporária privada (0700, arquivos 0600, apagada logo depois), com os caminhos num JSON no stdin
    (`{"version":1,"kind":"ocr","mode","images":[...],"channels","alphabet","ocr_lang","lang_hint","cjk","preprocess"}`;
    base64 opcional). Saída: `{"outputs":[...]}` (texto ou `{"text","confidence"}`) ou texto puro com `---` entre os canais.
    Depois o texto passa pela mesma limpeza, substituições, filtros de lixo/confiança, estabilização e tradução.
  - **Canal duplo**: o script recebe sempre as 2 imagens [A, B] numa chamada só quando qualquer canal muda; só o canal que
    mudou atualiza miniatura e texto (como nos motores do app). Em erro a miniatura continua aparecendo e o erro é mostrado
    em linguagem simples.
  - **Segurança** (a mesma da aba Scripts): aviso bem visível, confirmação com caminho e **SHA-256**, nova confirmação se o
    arquivo mudar, sem shell e sem janela, ambiente limpo, tempo limite (padrão **20 s**, 1–120 s), saída até 1 MB, limpeza
    de pastas temporárias esquecidas ao abrir.
  - **Testar script** com imagem de exemplo ou a sua região, canal único/duplo: mostra miniatura, imagem recebida, texto lido,
    confiança, tempo e o JSON enviado (sem caminhos completos). Contrato explicado na tela e exemplos para ver/copiar/salvar.
  - Seletor **OCR** da barra, barra de status e o painel "Original" mostram **Script de OCR** quando ele está lendo.
- **Exemplos** em `examples/scripts/` (comentados em pt-BR): `ocr_modelo_basico.py` (sem dependências), `ocr_tesseract.py`
  (OCR real com o Tesseract, só biblioteca padrão) e `ocr_rapidocr.py` (RapidOCR).
- Versão exibida como **4.1 beta**. 50 textos novos nos 20 idiomas. Novos endpoints (com token): `/api/ocr-script`
  (+ `inspect`, `approve`, `forget`, `test`).
- Testes: 23 novos testes do backend (contrato único/duplo, base64, JSON/texto, erros, tempo limite, hash alterado, ambiente
  limpo, pastas temporárias, exemplos com Tesseract/RapidOCR reais, pipeline único/duplo com miniatura, exclusividade,
  migração de configurações) e E2E da aba OCR (92 checagens).

## 4.0.9 — 2026-11-02

- **Verificação automática dos tradutores na abertura**: durante a intro ("Verificando tradutores… 2/6") os tradutores grátis
  — e os com chave salva, e LibreTranslate/Argos só se configurados — são testados **em paralelo** com uma frase curta e tempo
  limite curto. Os que responderem são **ligados sozinhos** e o cartão mostra **online** (ou o motivo da falha); nenhum é
  desligado. Linha de resultado e botão **Verificar agora** em Opções › Tradução; opção **Verificar tradutores ao abrir**
  (ligada por padrão). Não roda em modo Scripts nem em modo somente cache.
- **Continua em fila**: o primeiro tradutor ligado que responder entrega a tradução e os seguintes não são chamados; se ele
  falhar, o próximo assume (e o que falhou espera antes de ser tentado de novo).
- **MyMemory em 1º lugar** na ordem padrão (MyMemory, Google, Bing, Mozhi, Yandex, Apertium…). Migração única: quem atualiza
  tem o MyMemory movido para o topo sem perder o que ligou/desligou; se reordenar depois, a sua ordem é respeitada.
- **Nova aba Scripts** (Opções › Scripts): use o **seu próprio script de tradução** no lugar dos tradutores ou da IA — só um
  modo fica ativo por vez. Contrato: **recebe uma ou duas entradas em string e retorna uma ou duas saídas em string** (JSON
  no stdin; JSON `{"outputs": [...]}` ou texto puro no stdout, `---` entre os canais). Canal único e duplo (no duplo o script
  recebe A e B numa chamada só). Qualquer tipo de arquivo: .py, .js, .ps1, .bat/.cmd, .sh, .rb, .php, .lua, .pl, .exe.
  - **Aviso** bem visível para usar só scripts próprios ou confiáveis.
  - **Segurança leve**: confirmação com caminho e **SHA-256**, nova confirmação obrigatória se o arquivo mudar, execução sem
    shell e sem janela, ambiente limpo (sem token do programa nem chaves), tempo limite (padrão 15 s, 1–120 s) com
    encerramento do processo, saída limitada a 1 MB, UTF-8.
  - **Testar script** (canal único/duplo), erros explicados em linguagem simples, contrato descrito na tela e **exemplos**
    para ver, copiar ou salvar.
- **Exemplos** em `examples/scripts/` (comentados em pt-BR): `mymemory_tradutor.py` (Python, API do MyMemory só com
  `urllib`), `glossario_offline.js` (Node.js, glossário offline, texto puro) e `modelo_basico.py` (modelo mínimo).
- Banners nas abas Tradução e IA quando o modo Scripts está ligado; o painel da direita mostra "Script" como motor.
- 98 textos novos traduzidos nos 20 idiomas. Novos endpoints (com token): `/api/script` (+ `inspect`, `approve`, `forget`,
  `test`) e `/api/translation/autocheck`. Testes: 24 novos testes do backend (fila, verificação automática, scripts: único/
  duplo, JSON/texto, tempo limite, erro, hash alterado, ambiente) e E2E da aba Scripts (42 checagens).

## 4.0.8 — 2026-10-31

- **Tradutores refeitos** (Opções › Tradução). Investigação: o *deep-translator* era bloqueado/limitado pelos serviços, todas as
  instâncias públicas do **Lingva** pararam ou devolviam o texto sem traduzir e o LibreTranslate público passou a exigir chave —
  por isso só o MyMemory entregava texto. Agora são **14 serviços**, cada um com **cartão próprio**:
  - **Grátis, sem chave**: Google Translate e Bing Translator (endpoints públicos, chamados direto, sem biblioteca), Yandex
    Translate (os três marcados **não oficial**, com aviso), MyMemory (e-mail opcional sobe o limite de 5.000 para 50.000
    caracteres/dia), **Mozhi** (novo; substitui o Lingva, escolhe instância sozinho, motor DuckDuckGo/Bing, Yandex ou Google)
    e **Apertium** (novo; código aberto).
  - **Servidor próprio**: LibreTranslate (endereço + chave opcional; o libretranslate.com exige chave).
  - **Com chave grátis** (só colar a chave): **DeepL**, **Azure AI Translator** (chave + região), **Google Cloud Translation**,
    **Baidu Fanyi** (APP ID + chave), **Youdao** (App Key + segredo) e **NiuTrans** — implementados pela documentação oficial,
    cada um com "Como conseguir a chave" e link oficial.
  - **Offline**: Argos Translate (opcional).
- Cada cartão mostra **quem recebe o texto** (empresa e país), o **limite grátis**, ordem (↑ ↓), liga/desliga, status
  (online / não testado / não configurado / em espera / erro) e um **Testar** que traduz um texto de exemplo só com aquele
  serviço (ignora cache e liga/desliga; origem automática ou escolhida). **Testar os ligados** testa todos. Nada é testado
  sozinho ao abrir a aba.
- **Chaves e o e-mail do MyMemory criptografados** como a do Gemini (DPAPI no Windows; chaveiro/AES-GCM no Linux), mascarados
  na interface, fora de logs/exportações e apagáveis com **Remover chave**. Nenhuma chave vai na URL (cabeçalhos/corpo HTTPS);
  os pedidos não seguem redirecionamentos e as respostas de erro não são registradas (algumas ecoam a chave).
- **Erros por serviço com motivo claro** (sem chave, chave recusada, cota, muitas requisições, bloqueado, idioma não suportado,
  devolveu o próprio texto, sem internet…) — no teste de cada cartão e no teste da cadeia. A cadeia continua com o próximo
  serviço quando um falha; erros de configuração/chave esperam mais antes de tentar de novo. Detecção de "eco" (serviço que
  devolve o texto sem traduzir).
- **Migração automática**: quem usava o Lingva passa para o Mozhi; traduções antigas do Lingva no cache são apagadas
  (podiam ser o texto original sem tradução). Ordem e serviços ligados são preservados.
- Removidos: **Lingva** (morto) e a dependência **deep-translator** (+ beautifulsoup4).
- Novo endpoint (com token): `POST /api/translation/engine_test {engine, text, src, tgt}`; `/api/translation/engines` traz os
  dados de cada serviço (sem chaves). Testes: 44 novos testes do backend com HTTP simulado e E2E da aba Tradutores (31 checagens).

## 4.0.7 — 2026-10-27

- **Link do tutorial atualizado**: o botão **Tutorial** da janela de Ajuda agora abre o tutorial novo e completo, em 20 idiomas:
  <https://cleitinhodev.github.io/homepage/projects/easy-game-translator-tutorial/> (antes: página antiga da v1 no bugzinho.com).
  Os demais links (site, doação `https://www.bugzinho.com/donate`, YouTube, Patreon, GitHub) não mudaram. README e `homepage` do
  `package.json` também apontam para o tutorial novo; `npm run check:links` e o E2E da janela de Ajuda conferem o endereço.
- **Linux no `main`**: o ajuste do `EGTBackend.spec` da branch `linux-build` (não empacota as bibliotecas X11/libstdc++/libgcc de
  quem compila, para rodar em distros com glibc mais antiga) foi incorporado; o release passa a trazer Windows (instalador e
  portátil) **e** Linux (AppImage e `.deb`) juntos. Não afeta o Windows.
- Sem outras mudanças de funcionamento. A 4.0.6 continua como versão estável (branch `stable-4.0.6`).

## 4.0.6 — 2026-10-19

- **Chaves de API criptografadas** (Gemini, Azure/Microsoft, LibreTranslate). Windows: **DPAPI** (`CryptProtectData`, escopo do
  usuário atual, entropia própria do app, sem diálogos) — o `settings.json` guarda `{"enc": "dpapi:v1:…"}` e uma cópia dele não
  funciona em outro PC/usuário. Linux: chaveiro do sistema (Secret Service) quando disponível; senão AES-256-GCM com chave
  derivada (scrypt) de `/etc/machine-id` + usuário + sal aleatório em `vault.salt` (0600) — mais fraco que o DPAPI (documentado).
  Migração automática na 1ª abertura: o texto puro é criptografado e apagado (gravação atômica, sem `.bak`/`.tmp` com a chave).
  Chave ilegível neste PC → tratada como "sem chave", com o aviso *"A chave salva não pode ser lida neste computador. Cole a
  chave novamente."*. As chaves nunca vão para log (filtro que mascara padrões de chave em todo log e na aba Reportar Erros),
  nem para a interface (máscara), exportações ou perfis; o Gemini lê a chave só na hora da chamada.
- **Remover chave** (Opções › IA e Opções › Tradução), com confirmação: regrava as configurações sem a chave sobrescrevendo a
  cópia antiga, apaga sobras `.tmp`/`.bak`/`.old`, procura a chave em logs e arquivos da pasta de configuração (texto e SQLite) e
  troca por `[chave removida]`, limpa o backend (motores e esperas) e a interface. Se houver `GEMINI_API_KEY`/`GOOGLE_API_KEY`,
  avisa; no Windows oferece (2ª confirmação) apagar a variável **do usuário** (`HKCU\Environment` + aviso `WM_SETTINGCHANGE`);
  variável do sistema (HKLM) nunca é tocada — o app explica como remover manualmente.
- **Aba IA refeita**: um único seletor **Desligada | Gemini | Ollama** (substitui o interruptor + provedor; configurações antigas
  são migradas). Só a IA escolhida entra na cadeia — com Ollama selecionado o Gemini nunca é chamado. Cartões separados, cada um
  com seu **Testar** (testa sem precisar selecionar e sem mexer no outro):
  - **Gemini**: aviso no topo para acompanhar o consumo de tokens no site oficial (link para o Google AI Studio), lista de
    modelos (`gemini-3.5-flash-lite` recomendado/padrão, `gemini-3.8-flash`, `gemini-flash-latest`, **Outro…** para digitar)
    — uma escolha explícita nunca é trocada sozinha. Erros amigáveis e traduzidos: 404 → *modelo não disponível para a sua chave,
    escolha gemini-3.5-flash-lite*; 400/401/403 → *chave inválida ou sem permissão*; 429 → limite de uso.
  - **Ollama**: endereço, status do servidor (rodando / não encontrado), modelos instalados (`/api/tags`) + **Outro…**.
  - Novos endpoints (todos com o token): `POST /api/ai/test {provider, model?, url?}`, `POST /api/ai/ollama/status`,
    `POST /api/secrets/remove`, `GET /api/secrets/env`, `POST /api/secrets/env/remove`.
- **Intro**: as luzes giram sem parar até a música acabar (antes a animação de piscar anulava a posição das luzes e elas sumiam
  atrás da logo) e a logo cresce devagar durante toda a intro (1,0 → 1,07, com brilho pulsando). Pular (clique/Esc/Enter),
  "Tocar a intro completa", fim pelo áudio/temporizador e "reduzir animações" (sem rotação, escala mínima) continuam.
- README: bloco **Iniciantes** (passo a passo para Windows e Linux), **Perguntas frequentes** e **Segurança e privacidade** (o que
  fica no PC, o que é enviado e para onde, criptografia por sistema e como remover a chave).
- Linux a partir do código: `backend/requirements.txt` usa o `rapidocr` v3 no Python 3.13+ e `cryptography` (fora do Windows);
  novo `npm run dist:linux` (AppImage).
- `check:links` também confere os links do README/docs. Testes novos: `backend/tests/test_secrets.py` (DPAPI simulado,
  AES-GCM, migração, nada em texto puro no disco, remoção, variável de ambiente simulada, seleção da IA, teste por provedor e
  mapeamento de erros) e E2E `scripts/e2e/ai.cjs` e `scripts/e2e/introframes.cjs`.

## 4.0.5 — 2026-10-19

- **Menus suspensos sempre inteiros dentro da janela** (Fonte, Perfil, Alfabeto, OCR, Traduzir para, idioma e fonte nas
  Configurações, fonte no painel do Box): o menu é desenhado por cima de tudo (portal, `position: fixed`) e posicionado a partir
  do botão com margem de 8 px — abre **para cima** quando há mais espaço acima, **desliza na horizontal** para caber (também em
  árabe/RTL), limita **altura e largura** ao espaço disponível com rolagem interna (a opção escolhida já aparece visível) e se
  **reposiciona** ao redimensionar, rolar ou mudar o zoom. Fecha com Esc, clique fora ou quando a janela perde o foco.
  Animação (a origem segue o lado em que abriu), teclado (↑ ↓ Home End Enter) e "reduzir animações" continuam iguais.
- Teste E2E `scripts/e2e/dropdowns.cjs`: 800×500, 940×640 (mínimo), 1000×600, 1280×800 e maximizada, em pt-BR, árabe (RTL) e
  alemão, zoom 80 %/125 %, redimensionar com o menu aberto, Configurações e painel do Box (780×210, 420×300, 320×520) —
  confere que o retângulo de cada menu fica 100 % dentro da janela.
- A versão exibida (barra de título, Ajuda, Atualizações) vem do app; o backend é o mesmo da 4.0.4 (sem mudanças).

## 4.0.4 — 2026-10-19

- **Fonte do texto**: seletor ao lado do tamanho da fonte (barra principal), nas Configurações › Geral e no painel do Box —
  14 opções (padrão, 6 de sistema e 7 embutidas sob licença OFL: Inter, Nunito, Poppins, Atkinson Hyperlegible, Press Start 2P,
  Orbitron, Bangers), cada uma com alternativas para CJK, árabe, tailandês, hindi e cirílico. Salva no perfil.
- **Interface em 20 idiomas**: pt-BR, en, es, fr, de, it, ru, uk, pl, tr, nl, id, vi, th, ar (direita→esquerda), hi, ja, ko,
  zh-CN, zh-TW. Escolha em Configurações › Geral; na primeira execução segue o idioma do sistema (senão, inglês).
  Menus da bandeja e caixas de diálogo seguem o idioma escolhido.
- Link de doação da Ajuda: <https://www.bugzinho.com/donate>.

### Ajude a traduzir (veja o README)
Os textos ficam em `shared/i18n/<código>.json` (chaves planas; `pt-BR.json` é a referência). Os idiomas além de pt-BR e en foram
gerados com **ajuda de tradução automática** e revisados nos termos principais — podem ter frases estranhas. Para corrigir, edite o
arquivo do idioma mantendo `{n}`, `{name}` etc. e os nomes OCR, Tesseract, CleitinhoDEV e Nina, rode `npm run check:i18n` e envie.
Fontes e licenças: `THIRD_PARTY_NOTICES.md`.

## 4.0.3 — 2026-10-19

**Gerenciador de componentes** em *Opções › Atualizações* — uma ajuda **opcional** para instalar o que o programa pode usar.
O programa continua funcionando exatamente como antes, sem instalar nada: tudo que já vem junto segue valendo.

- **Linguagem simples**: cada linha mostra "Já está funcionando", "Faltando" ou "Opcional", com o tamanho ("Precisa baixar (45 MB)") e
  **um botão principal** (Instalar / Atualizar / Como instalar). No topo aparece "Tudo certo, nada a instalar" quando não falta nada.
  O que é recomendado depende só do que você escolheu usar (por exemplo, o leitor de texto/idioma selecionado, tradução offline ou o modelo de IA).
- **Como funciona cada download**: o programa **verifica** a fonte oficial → mostra o **tamanho** → você **confirma** → baixa com **barra de progresso**
  (velocidade, tempo restante, cancelar e continuar de onde parou). Sem internet, mostra uma mensagem calma e as instruções manuais.
- **Só fontes oficiais** (HTTPS): PyPI/pythonhosted, python.org, GitHub (releases e tessdata), ollama.com/registry.ollama.ai, UB Mannheim (instalador do Tesseract)
  e argos-net.com. Outros endereços são recusados, inclusive em redirecionamentos. A integridade é conferida com SHA-256 (PyPI, GitHub) ou hash do Git (idiomas do Tesseract) quando a fonte publica.
  O site do Tesseract e o do Python não publicam hash junto do instalador: o programa avisa e você confere a assinatura ao abrir.
- **Instaladores nunca rodam sozinhos**: "Abrir instalador" pede confirmação e só abre arquivos baixados por este programa.
- **Botão Pasta** em cada linha abre a pasta do componente (para você colocar ou trocar arquivos), **Mudar pasta…** escolhe outro local
  (o que já existe é copiado, nada é apagado), **Reconhecer arquivos** relê a pasta e **Remover** (com confirmação) só apaga o que está dentro da pasta de componentes.
- **Avançado / Como instalar manualmente** (recolhido por padrão): links oficiais, comandos com botão de copiar, onde colocar arquivos e detalhes técnicos.

**Pasta de componentes (como funciona)**: tudo que o programa baixa fica numa pasta gravável do usuário — por padrão `<pasta de configuração>/components`
(no Windows, `%APPDATA%\Easy Game Translator\components`; abra pelo botão *Pasta dos componentes*), nunca dentro da pasta de instalação.
Na partida do backend essa pasta é preparada e o subdiretório `site-packages` é **adicionado ao fim** do caminho de módulos do Python:
o que vem embutido no programa sempre tem prioridade, então nada que você baixar pode substituir ou quebrar o que já funciona.
Pacotes Python são instalados com o `pip` de um Python **instalado no computador** (`pip install --target`), nunca no próprio programa;
se o Python do computador for de outra versão, o programa pede só binários compatíveis. Idiomas do Tesseract (`.traineddata`), modelos do RapidOCR
(`det/rec/cls.onnx`) e modelos do EasyOCR (`.pth`) colocados nas respectivas pastas são usados automaticamente.
A localização escolhida fica em `components.json` (fora do projeto).

**Limites honestos**: o programa instalado (.exe) é empacotado e **não consegue carregar** EasyOCR, PaddleOCR, Argos e o leitor do Windows
adicionados depois — nessas linhas aparece uma explicação simples e as instruções para rodar o programa a partir do código-fonte; o RapidOCR já vem dentro.
Tesseract, idiomas do Tesseract, Ollama (e seus modelos), gTTS e SpeechRecognition funcionam no programa instalado.
O Gemini não tem download: a linha leva para a aba IA, onde você cola a chave. Os instaladores baixados não são assinados por nós.
Esta versão não foi testada em um Windows real (testada em Linux com Electron + Wine para o empacotamento).

## 4.0.2 — 2026-10-18

- **Miniatura do painel "Original" sempre atual**: antes a imagem só era buscada ao definir a região (ou pelo botão de atualizar), então
  ficava presa na primeira captura. Agora o backend envia um evento `preview` (JPEG ≤480 px, qualidade 70) toda vez que a imagem capturada
  muda — mesmo que o texto lido seja igual — e também nos reprocessamentos forçados; vale para canal único e dual.
- **Ícone da Nina** (multi-tamanho 16–256 px) no aplicativo, barra de tarefas, bandeja, instalador, desinstalador, versão portátil e no executável do backend.
- **Intro completa**: a música de boas-vindas (`bemvindo.mp3`, ~7 s) toca até o fim antes de abrir a janela principal. Se o áudio falhar ou
  não houver dispositivo de som, usa a duração conhecida como temporizador (limite de segurança: duração + 3 s). Em *Opções › Geral* há
  "Tocar a intro completa" (desligado = intro curta de 3 s); "Mostrar a intro" desliga tudo como antes. Clique/Esc/Enter ainda pulam.

## 4.0.1 — 2026-10-16

- **Reprocessamento imediato**: trocar idioma de destino, motor/alfabeto de OCR, pré-processamento, glossário/substituições,
  "somente cache", motor de tradução ou perfil refaz a leitura na hora, mesmo com a imagem parada. Só o idioma/motor de tradução
  reaproveita o último texto do OCR; OCR/alfabeto/pré-processamento recapturam e rodam o OCR de novo. O cache inclui o idioma de destino.
  A interface mostra "Traduzindo…" (janela principal, canal duplo e Box Mode) até chegar a nova tradução.
- **Botão de fechar** das Opções, da Tradução manual, da Ajuda e dos demais painéis fica no canto superior esquerdo (com a
  faixa dos botões do Windows livre). `Esc` continua fechando.

## 4.0.0 — 2026-10-16

Primeira versão da v4: interface nova em **Electron + React** (no lugar do Tkinter da v3), mantendo o motor Python da v3 como
backend local (FastAPI, `127.0.0.1` + token). Canal único/duplo, Box Mode, perfis, glossário/substituições, histórico,
cache SQLite, vários motores de OCR (RapidOCR embutido, Tesseract, EasyOCR…) e de tradução, IA opcional, atalhos globais,
bandeja, intro com a Nina, interface em pt-BR e English.

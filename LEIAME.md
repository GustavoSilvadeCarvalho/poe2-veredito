# PoE2 Veredito (protótipo)

Janelinha que fica por cima do jogo. Você passa o mouse num item, aperta **Ctrl+C** (ou **Ctrl+Alt+C**, que dá mais detalhe) e ela responde **PEGAR**, **VENDER**, **CONFERIR** ou **DESCARTAR**, com:

- **Preço realista**: mediana dos ~10 anúncios mais baratos de itens *parecidos com o seu* (sem os muito abaixo do resto, que costumam ser erro ou isca), em Exalted. "Rápido" é o mais barato, para vender na hora.
- **Percentil**: em armas e armaduras, quantos % dos itens à venda da mesma categoria e nível (±8) o seu supera em DPS ou defesa. Ex.: "Melhor que 37% dos 200 à venda".
- **Qualidade das rolagens** (com Ctrl+Alt+C): o quanto os mods estão perto do máximo.
- Se **serve pra você** (nível e atributos) e quais **mods são do seu build** (muda com a classe: Witchhunter olha vida, evasão, resistências, dano de gelo...).

## Regras da GGG
O programa **não lê a tela, não aperta teclas e não injeta nada no jogo**. Ele lê a área de transferência **uma vez por cópia**: consulta só o contador de alterações do Windows e lê o texto quando você copia algo. Também lê o `Client.txt` do jogo (veja "Personagem") e consulta o site oficial de trade, respeitando os limites de requisição que o site informa.

**Risco:** a [página de desenvolvedores da GGG](https://www.pathofexile.com/developer/docs) só dá suporte às APIs documentadas, e a busca do trade usada aqui não está entre elas. Use por sua conta.

## Como instalar (Windows)
**Com o instalador (recomendado):** baixe o `PoE2-Veredito-x.y.z-Setup.exe` da página de Releases do repositório e rode. Ele instala na sua pasta de usuário, sem pedir administrador, e cria o atalho no menu Iniciar. Quando sair uma versão nova, o app baixa, instala e reabre sozinho ao ser aberto. Se você já tiver copiado um item, ele não interrompe: mostra o botão **Atualizar**. Para sempre decidir no botão, use `"atualizar_sozinho": false`. Suas configurações ficam em `%APPDATA%\PoE2Veredito\config.json` e não se perdem.

**Pelo código:** instale o Python 3.12 (`winget install Python.Python.3.12`), extraia a pasta e dê dois cliques em **iniciar.bat**.

**Gerar o instalador no seu PC:** com Python e Inno Setup 6 (`winget install JRSoftware.InnoSetup`), rode **construir.bat**. O instalador sai em `dist\`.

## Publicar uma versão nova
1. Mude `VERSION` em `veredito/version.py` (ex.: `0.4.1`).
2. Faça commit e crie a tag igual: `git tag v0.4.1 && git push --tags`.
3. O GitHub Actions roda os testes, gera o instalador e publica a Release. Os apps instalados passam a oferecer a atualização.

A atualização automática lê as Releases sem login, então o repositório precisa ser público.

Se aparecer "HTTP 403", o site quer que você esteja logado: entre em pathofexile.com no navegador, pegue o cookie `POESESSID` (F12 > Aplicativo > Cookies) e cole em `"poesessid"` no config.json. Ele fica só no seu PC e só é enviado para pathofexile.com.

## Como o preço é calculado
1. **Concorrentes**: mesma categoria, não-únicos, um anúncio por vendedor, que peça no máximo um pouco mais de nível que o seu (`faixas_nivel`: +8 até o nível 50, +4 depois; do 60 para cima, sem limite). Item espelhado ou santificado fica de fora.
2. **Percentil** (armas e armaduras): quantos à venda têm DPS ou defesa igual ou maior que o seu.
3. **Critérios de comparação**:
   - Vida, resistências elementais e de caos são somadas como no site (mods *pseudo*). Mod fraturado, profanado ou criado é procurado como o mod comum, e o mesmo mod em duas linhas é somado. Cada ponto de Força conta 2 de vida, como lá. Espírito e velocidade de movimento também entram.
   - Cada mod recebe um peso (`pesos_mods`). Só os 4 de maior peso entram (`max_mods_busca`). Com 4 mods, o concorrente precisa bater 3 deles (`mods_folga`). Se vierem mais de 300 concorrentes (`apertar_acima_de`), ele exige os 4. Mods fracos (`mods_fracos`, atributos abaixo de 25) ficam de fora.
   - **Botas**: a velocidade de movimento é obrigatória. Com 27% de MS, os concorrentes precisam ter pelo menos 25%. Sem MS, compara só com botas sem MS.
   - **Armaduras**: a defesa vira filtro secundário (pelo menos 80% da sua). O site filtra pela defesa com 20% de qualidade, então o app faz a mesma conversão no seu item. Peça híbrida usa as duas defesas, e o Escudo de Energia conta 3x para decidir isso, porque os números dele são menores (`defesa_secundaria_min`).
   - **Implícito do peito**: cada base tem o seu. O app faz mais uma busca só com quem tem o mesmo implícito; se sair 1,3× mais caro ou mais (`implicito_ganho_min`), esse vira o preço. Com menos de 3 à venda e bem mais caros, o veredito é CONFERIR. Para desligar: `"comparar_implicito": false`.
   - **Joias, frascos e talismãs**: todo mod conta (`peso_mod_joia`).
   - **Armas**: DPS a partir de 90% do seu, sem limite de cima, calculado com 20% de qualidade, como o site faz. Se o dano for quase todo físico (70% ou mais), compara só o DPS físico; se for quase todo elemental, só o elemental. Mods de alto impacto (+nível de habilidades, crítico, velocidade de ataque de 10% ou mais) também entram, e a janela avisa.
   - Dano flat baixo (`Adds # to # ... Damage` com média abaixo de `flat_fisico_min` 6, `flat_elemental_min` 10 ou `flat_caos_min` 8) é tratado como mod fraco.
   - Se achar menos de 3 concorrentes, afrouxa em até 2 passos: 1º tira o critério mais fraco, 2º tira o filtro de defesa das armaduras. A MS das botas e a faixa de DPS das armas nunca saem. Se um critério de peso 7 ou mais sair, a janela avisa que o preço é um piso.
4. **Iscas**: só sai da conta o preço muito abaixo do seguinte: mais de 3× com 7 ou mais preços (`isca_fator_amostra_grande`), mais de 10× com 4 a 6 (`isca_isolada_fator`). No máximo 3 anúncios. Com 5 ou mais de compra direta, também sai quem vende por mensagem por menos da metade do mais barato deles. O preço realista é a mediana dos 10 seguintes, e o "rápido" é o mais barato que sobrou. O descarte fixo dos mais baratos vem desligado, porque tirava anúncios bons; dá para religar em `descartar_iscas`.
   - **Teto**: o preço nunca passa do segundo anúncio mais barato igual ou melhor que o seu.
   - **Baratos piores**: se metade dos 10 mais baratos é pior que o seu, o app faz outra busca, só com iguais ou melhores, e o preço fica entre os dois grupos (no máximo o dobro do primeiro).
5. **Dispersão**: com até 6 preços, se o maior passar de 10× o menor, nada é descartado e a faixa já conta como dispersa. Fora isso: menos de 5 preços, ou o maior acima de 5× a mediana ou de 10× o menor, gera o aviso "Faixa de preços muito dispersa". Nesse caso a confiança fica Baixa e o veredito usa o menor preço. Se o menor não vale a venda mas a mediana vale, o veredito é CONFERIR.
6. **Poucos parecidos**: com menos de 3 preços, um item com mod forte, com DPS ou defesa acima de 70% dos outros, ou com algum preço que valha a venda recebe CONFERIR em vez de DESCARTAR.
7. **Mod bom ou fraco**: para contar como "do seu build", o mod precisa do valor mínimo de `minimos_mods` e `minimo_resistencia`. Esses mínimos valem no nível 65 e caem junto com o seu nível.
8. **Confiança**: Alta com 15 ou mais concorrentes com preço, Média com 6 a 14, Baixa com até 5.
9. **Corrompidos**: item limpo só é comparado com itens limpos, e corrompido só com corrompidos (`separar_corrompido`).
10. **Espaço para craft**: um raro com 2 ou mais mods fortes de tier 3 ou melhor e prefixo ou sufixo livre recebe um aviso, porque pode valer mais que o preço dos parecidos. Precisa copiar com Ctrl+Alt+C. Nesse caso o app não manda DESCARTAR.
11. **Bases brancas**: item branco só é comparado com brancos da mesma base e de ilvl igual ou maior. Base mágica de ilvl 75 ou mais, só com mágicas. Encaixe a mais ou qualidade acima de 20% entra na busca, porque a base excepcional vale mais.
12. **Únicos**: além do preço comum, o app busca o mesmo único com os até 3 valores altos (70% da faixa ou mais, `unico_rolagem_alta`) iguais aos seus. Se sair 1,3× mais caro ou mais (`unico_ganho_min`), esse vira o preço. Precisa copiar com Ctrl+Alt+C. Valores em que menos é melhor ficam de fora.
13. **Barato e superado**: se o preço fica até 1,2× `vender_min_ex`, sem procura, e metade ou mais dos 10 mais baratos é melhor que o seu, o veredito é DESCARTAR.
14. **Mercado cheio**: com 10.000 ou mais parecidos à venda, a janela avisa que pode demorar para vender, a não ser que 3 ou mais dos 10 mais baratos tenham procura.

## Para vender
- **Como anunciar**: quando o veredito é VENDER, o app sugere um preço inicial e quanto baixar se não vender. Se houver dois itens melhores ou iguais ao seu mais baratos, ou um de compra direta parado há um dia, sugere ficar abaixo; se os 3 ou mais baratos forem todos piores, sugere pedir mais (até 1,5× o preço comum). É uma sugestão calculada pelos anúncios, não uma garantia.
- **Revisar o que já está à venda**: copie um item que já tem preço. O veredito vira BAIXAR, SUBIR ou MANTER, e o seu próprio anúncio sai da conta.
- **Anúncios usados no preço** (aba **Anúncios**): os 10 mais baratos que entraram na conta, com idade e a diferença para o seu item: ▲ tem mais, ▼ tem menos, = até 5% de diferença. Os números das runas não contam nos mods, mas contam no DPS e na defesa. Se algo parecer estranho, abra no trade.
- **Vários itens seguidos**: cada Ctrl+C entra na fila. Use ◀ ▶ ou clique na aba **Copiados** para rever. Ela também soma quanto valem os itens para vender.
- **Currency, runas, essências, omens e gemas brutas**: o preço vem do poe.ninja, pelo nome em inglês, sem gastar o limite do trade.

## A janela
- **Abas**: *Resumo* (como anunciar, régua com os preços à venda e se serve em você), *Anúncios*, *Detalhes* e *Copiados*.
- **Botões do topo**: alfinete (ficar por cima do jogo), setas (modo compacto, só com o veredito e o preço) e engrenagem (Ajustes).
- **Ajustes**: a partir de quanto vender, animações, opacidade, liga, registro e **Criar atalho na área de trabalho**, que abre o app com o ícone dele.
- As animações também ficam desligadas se "Efeitos de animação" estiver desligado no Windows.
- A janela volta para o lugar e o tamanho em que foi fechada.

## Personagem (Client.txt)
Com `auto_personagem` ligado (padrão), o app lê o nível e a classe do `logs\Client.txt` do jogo a cada 15 segundos. Ele procura nas pastas padrão da GGG e da Steam. Se o seu jogo está em outro lugar, coloque o caminho em `client_txt`. Se você joga com vários personagens, coloque o nome em `personagem`. Para usar o nível e a classe do config, desligue `auto_personagem`.

O log não registra atributos. Com `"atributos": "auto"` o app confere só o nível. Para conferir os atributos, use os números da tela de personagem, por exemplo `{"str": 120, "dex": 90, "int": 40}`.

## Liga
A liga padrão é **Conquerors of Wraeclast**. Na abertura, o app confere a liga do config.json na lista oficial do trade e no poe.ninja. Se ela não existir, aparece uma faixa vermelha com um seletor das ligas válidas. A cotação muda muito entre ligas: em dez/2026, 1 Divine valia cerca de 312 ex em Conquerors e 17 ex em Standard.

## Configurações principais (config.json)
O `config.json` só precisa ter o que você quer mudar. A lista completa, com os valores padrão, está em `config.exemplo.json`.

| chave | o que faz |
|---|---|
| `nivel`, `atributos` | seu nível e seus atributos atuais (Força/Destreza/Inteligência) |
| `preset` | `padrao` (vende a partir de 1 ex), `endgame` (2 ex), `limpeza` (5 ex) ou `personalizado` |
| `vender_min_ex` | com `personalizado`: a partir desse preço o veredito é VENDER |
| `vender_se_sobrar_espaco_ex` | com `personalizado`: entre este valor e o de cima, VENDER só se sobrar espaço. Abaixo dele, DESCARTAR |
| `faixas_nivel` | janela de nível por faixa de nível do item |
| `pesos_mods`, `mods_fracos` | quais mods importam na comparação |
| `minimos_mods`, `minimo_resistencia` | valor a partir do qual um mod conta como bom |
| `botas_ms_tolerancia` | quantos pontos de % abaixo da sua faixa de MS ainda contam |
| `faixa_dps`, `faixa_defesa_min`, `fator_valor_mod` | o quão parecido o concorrente precisa ser |
| `descartar_iscas`, `confianca` | proteção contra price-fixers e níveis de confiança |
| `mods_desejados`, `mods_por_classe` | mods que contam como "do seu build". Com `"auto"`, usa a lista da sua ascendência ou classe (`Witchhunter` já vem pronta) e, se não houver, a `padrao`. Também aceita uma lista fixa |
| `sempre_no_topo`, `compacto`, `animacoes`, `opacidade`, `janela` | aparência da janela. Mudam sozinhos pelos botões do app |
| `atualizar_sozinho` | instala a versão nova ao abrir, sem perguntar (só no app instalado) |
| `status_anuncio` | `available` (compra imediata ou online), `securable` (só compra imediata), `any` |

## Teste rápido sem janela
Copie um item no jogo e rode **testar_conexao.bat**. Ele mostra no terminal o que encontrou.

Dados de bases e modificadores vêm do projeto Exiled Exchange 2 (licença MIT), gerados com `tools/gerar_dados.py`. O ícone e os desenhos da janela são gerados com `tools/gerar_icone.py` (precisa do Pillow). A fonte dos títulos é a Cinzel (licença OFL, em `assets/fontes`).

## Registro das consultas
O app guarda as últimas 200 consultas em `registro/consultas.jsonl`: o item, as buscas, os anúncios lidos e o veredito. Serve para descobrir por que um preço saiu errado. Fica só no seu computador e não tem nome de vendedor. Para desligar: `"registrar_consultas": false`.

"""Configuração padrão e leitura do config.json.

Tudo que muda o cálculo de preço e o veredito fica aqui, com nome em português.
O config.json do usuário só precisa ter o que ele quiser mudar: o resto vem daqui.
"""
from __future__ import annotations

import json
import os

from .paths import SOURCE_ROOT, user_dir

CONFIG_PATH = os.path.join(user_dir(), "config.json")
_OLD_CONFIG = os.path.join(SOURCE_ROOT, "config.json")  # versão em zip guardava ao lado do app

# lista única das versões até 0.4.2 (pensada para Witch); hoje é o perfil "padrao"
_MODS_PADRAO = ["Spirit", "Espírito", "Energy Shield", "Escudo de Energia", "Level of all",
                "Nível de todas", "Aura", "Reservation", "Reserva", "Presence", "Presença",
                "Intelligence", "Inteligência", "Resistance", "Resistência", "maximum Life",
                "Vida máxima", "maximum Mana", "Mana máxima", "Minion", "Lacaio"]

DEFAULT_CONFIG = {
    # --- você ---------------------------------------------------------------
    "config_versao": 5,
    "liga": "Conquerors of Wraeclast",
    # nível e classe vêm do Client.txt do jogo quando "auto_personagem" está ligado.
    # Os valores abaixo valem só se o log não for encontrado ou se você desligar a leitura.
    "auto_personagem": True,
    "client_txt": "",                 # caminho do Client.txt, se não estiver no lugar padrão
    "personagem": "",                 # nome do personagem, se você joga com vários
    "nivel": 60,
    "classe": "Witch",
    # "auto" = não confere números de atributo (o log não tem). Para conferir, use
    # {"str": 120, "dex": 80, "int": 40} com os valores da sua tela de personagem.
    "atributos": "auto",
    "folga_nivel": 2,

    # --- veredito -----------------------------------------------------------
    # "padrao": vende de 1 ex pra cima. "endgame": 2 ex. "limpeza": 5 ex (limpa o baú rápido).
    # "personalizado": usa os dois valores abaixo.
    "preset": "padrao",
    "vender_min_ex": 1.0,
    "vender_se_sobrar_espaco_ex": 0.3,
    "presets": {
        "padrao": {"vender_min_ex": 1.0, "vender_se_sobrar_espaco_ex": 0.3},
        "endgame": {"vender_min_ex": 2.0, "vender_se_sobrar_espaco_ex": 0.5},
        "limpeza": {"vender_min_ex": 5.0, "vender_se_sobrar_espaco_ex": 1.0},
    },

    # --- quem conta como concorrente ----------------------------------------
    # Janela de nível de requisito: a primeira faixa cujo "ate_nivel" cobre o item vale.
    "faixas_nivel": [{"ate_nivel": 50, "faixa": 8}, {"ate_nivel": 999, "faixa": 4}],
    "ilvl_alto": 75,                  # a partir daqui o ilvl aparece e conta em bases brancas/mágicas
    "faixa_dps": [0.90, 1.15],        # DPS dos concorrentes entre 90% e 115% do seu
    "arma_fisica_min": 0.70,          # dano físico a partir de 70% do total: compara pelo DPS físico
    "arma_elemental_min": 0.70,       # o mesmo para dano elemental. Entre os dois, compara pelo DPS total
    "separar_corrompido": True,       # item limpo só é comparado com itens não corrompidos
    "armadura_usar_defesa": True,     # defesa entra como filtro secundário em armaduras
    "defesa_secundaria_min": 0.25,    # segunda defesa entra no filtro a partir de 1/4 da maior (ES conta 3x)
    "comparar_implicito": True,       # peito: busca também quem tem o mesmo implícito
    "implicito_ganho_min": 1.3,       # e usa esse preço se for ao menos 1,3x o comum
    "faixa_defesa_min": 0.80,         # concorrente precisa ter pelo menos 80% da sua defesa
    "fator_valor_mod": 0.80,          # mod do concorrente precisa ter >= 80% do seu valor
    "max_mods_busca": 4,              # usa só os N mods de maior peso
    "mods_folga": 1,                  # com 4+ mods, aceita concorrente que tenha N a menos
    "peso_minimo": 3,                 # mods abaixo deste peso não entram na busca
    "apertar_acima_de": 300,          # mais concorrentes que isso: exige todos os mods, sem folga (0 = nunca)
    "relaxar_busca": True,            # se achar < 3 concorrentes, afrouxa a busca e tenta de novo
    "relaxar_passos": 2,              # 1º: tira o mod mais fraco · 2º: tira o filtro de defesa (armaduras)
    "peso_mod_principal": 7,          # se um critério com esse peso ou mais sair, avisa que o preço é um piso
    "status_anuncio": "available",
    "registrar_consultas": True,      # guarda as últimas 200 consultas em registro/, só no seu computador

    # --- botas --------------------------------------------------------------
    "botas_ms_obrigatorio": True,
    "botas_ms_tolerancia": 0,         # pontos de % abaixo da sua faixa de 5 em 5 que ainda contam

    # --- armas --------------------------------------------------------------
    "armas_incluir_mods_impacto": True,
    "armas_mods_impacto": ["Level of all", "Critical", "Attack Speed"],
    "armas_velocidade_ataque_min": 10,  # % de velocidade de ataque a partir da qual conta como alta

    # --- pesos dos mods (procura pelo texto do mod em inglês) ----------------
    # Maior peso = entra primeiro na busca. 0 = nunca trava a busca.
    "pesos_mods": {
        "Level of all": 10,
        "Spirit": 9,
        "Movement Speed": 9,
        "maximum Life": 8,
        "Elemental Resistance": 6,
        "Chaos Resistance": 7,
        "Spell Damage": 7,
        "Cast Speed": 7,
        "Attack Speed": 7,
        "Critical": 6,
        "Adds # to # Physical": 7,
        "Adds # to # Fire": 6,
        "Adds # to # Cold": 6,
        "Adds # to # Lightning": 6,
        "increased Physical Damage": 7,
        "increased Elemental Damage": 6,
        "increased Fire Damage": 6,
        "increased Cold Damage": 6,
        "increased Lightning Damage": 6,
        "increased Chaos Damage": 5,
        "Rarity of Items": 6,
        "maximum Energy Shield": 5,
        "increased Energy Shield": 4,
        "maximum Mana": 3,
        "Minion": 5,
        "Aura": 6,
        "Reservation": 6,
        "Presence": 5,
        "Intelligence": 3,
        "Strength": 2,
        "Dexterity": 2,
    },
    # mods valiosos que a lista acima não cobre
    "pesos_extras": {
        "as Extra": 8,
        "Penetrat": 6,
        "additional Arrow": 9,
        "additional Projectile": 9,
        "additional bolt": 8,
        "Maximum Fire Resistance": 9,
        "Maximum Cold Resistance": 9,
        "Maximum Lightning Resistance": 9,
        "Maximum Chaos Resistance": 9,
        "all Maximum": 9,
        "all maximum": 9,
        "Projectile Speed": 3,
        "Area of Effect": 4,
        "Curse": 4,
        "Block chance": 4,
        "Cooldown Recovery": 5,
        "Skill Speed": 7,
        "Elemental Damage with Attacks": 6,
    },
    "peso_mod_joia": 5,               # joias, frascos e talismãs: todo mod entra na conta, com este peso
    "mods_fracos": ["Light Radius", "Attribute Requirements", "Accuracy", "Mana Regeneration",
                    "Life Regeneration", "Stun", "Thorns", "Flask", "Charm", "Life Leech", "Mana Leech",
                    "Mana on Kill", "Life on Kill"],
    # defesa contra crítico, roubo de vida e afins: mais fracos do que o texto deles faria parecer
    "mods_fracos_extras": ["Hits against you", "Leech", "per enemy killed", "per Enemy Hit"],
    "atributo_alto_min": 25,          # atributo abaixo disso vira mod fraco
    # dano flat ("Adds # to # ... Damage"): média (mín+máx)/2 abaixo disso vira mod fraco
    "flat_fisico_min": 6,
    "flat_elemental_min": 10,
    "flat_caos_min": 8,
    "peso_atributo_alto": 5,
    # Valor mínimo para um mod contar como bom, no nível 65 ou mais (abaixo disso o mínimo cai junto
    # com o nível). Vale a chave mais longa que aparecer no texto do mod em inglês. Joias não usam isto.
    "minimos_mods": {
        "# to maximum Life": 60,
        "# to maximum Mana": 60,
        "# to maximum Energy Shield": 40,
        "increased Energy Shield": 40,
        "increased Evasion": 40,
        "# to Evasion Rating": 100,
        "Deflection Rating": 8,
        "# to Spirit": 20,
        "increased Movement Speed": 20,
        "increased Attack Speed": 8,
        "increased Cast Speed": 12,
        "increased Physical Damage": 50,
        "increased Spell Damage": 40,
        "increased Cold Damage": 15,
        "increased Critical Hit Chance": 20,
        "Rarity of Items": 12,
        "Reload speed": 10,
    },
    "minimo_resistencia": 20,         # soma do mod: +8% em todas as elementais vale 24

    # --- iscas (price-fixers) -----------------------------------------------
    # Descarte fixo dos mais baratos: desligado, porque tirava anúncio bom. Para religar, por exemplo:
    # [{"min_resultados": 15, "descartar": 3}, {"min_resultados": 6, "descartar": 2}]
    "descartar_iscas": [],
    "iscas_min_amostra": 5,           # com menos preços que isso, nenhum é descartado como isca
    # preço(s) muito abaixo do seguinte = isca isolada, sai da conta: 10× com até 6 preços, 3× com 7 ou mais
    "isca_isolada_fator": 10,
    "isca_fator_amostra_grande": 3,
    "dispersao_amostra_pequena": 6,   # até aqui, max > dispersao_max_min × min é checado antes das iscas
    "dispersao_max_mediana": 5,       # maior preço > 5× a mediana = faixa dispersa
    "dispersao_max_min": 10,          # maior preço > 10× o menor = faixa dispersa
    # com esse tanto de anúncios de compra direta, quem só vende por mensagem abaixo desta fração do mais
    # barato deles é tratado como isca
    "isca_mensagem_min_diretos": 5,
    "isca_mensagem_fracao": 0.5,
    "confianca": {"alta": 15, "media": 6},
    # espaço para craft: tantos mods fortes, desse tier ou melhor, com prefixo ou sufixo livre
    "craft_mods_fortes": 2,
    "craft_tier_max": 3,
    # únicos: valor a partir desse ponto da faixa (em %) é alto, e tem busca própria. Ela só vira o preço
    # se sair pelo menos esse tanto mais cara que o preço comum
    "unico_rolagem_alta": 70,
    "unico_ganho_min": 1.3,
    "quase_perfeito_percentil": 95,
    "quase_perfeito_rolagem": 85,

    # --- seu build ----------------------------------------------------------
    # "auto" = usa a lista da sua ascendência (ou classe) em "mods_por_classe".
    # Para fixar a sua, troque "auto" por uma lista: ["maximum Life", "Spirit"].
    "mods_desejados": "auto",
    "mods_por_classe": {
        "padrao": _MODS_PADRAO,
        # Permafrost Bolts com besta (prioridades do guia do Maxroll) + resistências e atributos
        "Witchhunter": ["maximum Life", "Evasion", "Deflection", "Resistance", "Spirit", "Movement Speed",
                        "Cold Damage", "Physical Damage", "Attack Speed", "Level of all Projectile",
                        "additional bolt", "Reload speed", "Dexterity", "Strength", "all Attributes"],
    },

    # --- janela ---------------------------------------------------------------
    # tudo isto também muda pelos botões da janela
    "sempre_no_topo": True,           # fica por cima do jogo
    "compacto": False,                # só o veredito e o preço
    "animacoes": True,                # desliga sozinho se o Windows estiver com os efeitos desligados
    "opacidade": 1.0,                 # de 0.5 a 1
    "janela": [],                     # posição e tamanho, gravados ao fechar
    "atualizar_sozinho": True,        # app instalado: baixa e instala a versão nova ao abrir

    # --- conexão ------------------------------------------------------------
    "site": "www.pathofexile.com",
    "poesessid": "",
    "taxas_manuais_ex": {},
}

_DESCARTE_ANTIGO = [{"min_resultados": 15, "descartar": 3},
                    {"min_resultados": 6, "descartar": 2},
                    {"min_resultados": 0, "descartar": 1}]

# nomes antigos -> novos (configs da primeira versão continuam funcionando)
_RENAMED = {"vender_acima_ex": "vender_min_ex", "lixo_abaixo_ex": "vender_se_sobrar_espaco_ex"}


def resolve(cfg: dict) -> dict:
    """Aplica nomes antigos e o preset escolhido."""
    for old, new in _RENAMED.items():
        if old in cfg and new not in cfg.get("_user_keys", ()):
            cfg[new] = cfg[old]
    preset = cfg.get("preset", "padrao")
    if preset != "personalizado" and preset in cfg.get("presets", {}):
        cfg.update(cfg["presets"][preset])
    return cfg


def load_config(path: str = CONFIG_PATH) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if not os.path.exists(path) and path == CONFIG_PATH and os.path.exists(_OLD_CONFIG) \
            and os.path.abspath(_OLD_CONFIG) != os.path.abspath(path):
        with open(_OLD_CONFIG, encoding="utf-8") as f:
            old = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(old)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
        ver = user.get("config_versao", 1)
        if ver < 5:
            # a v1 gravava o config inteiro com liga Standard sem o usuário escolher
            if ver < 2 and user.get("liga") == "Standard":
                user["liga"] = DEFAULT_CONFIG["liga"]
            # atributos padrão antigos (nunca editados) viram "auto"
            if user.get("atributos") == {"str": 40, "dex": 40, "int": 160}:
                user["atributos"] = "auto"
            # lista padrão antiga (nunca editada) vira "auto": segue a classe do personagem
            if ver < 4 and user.get("mods_desejados") == _MODS_PADRAO:
                user["mods_desejados"] = "auto"
            # descarte fixo antigo (nunca editado): tirava anúncio bom, agora só sai o preço isolado
            if user.get("descartar_iscas") == _DESCARTE_ANTIGO:
                user["descartar_iscas"] = []
            user["config_versao"] = 5
            save_user_config(user, path)
        cfg.update(user)
        cfg["_user_keys"] = list(user)
    else:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
    return resolve(cfg)


def save_user_config(user: dict, path: str = CONFIG_PATH):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in user.items() if not k.startswith("_")}, f, ensure_ascii=False, indent=2)


def set_value(key: str, value, path: str = CONFIG_PATH):
    """Muda uma chave no config.json do usuário, mantendo o resto como está."""
    user = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
    user[key] = value
    save_user_config(user, path)

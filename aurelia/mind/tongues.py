"""What a sign in another language says in English, worked out on this computer.

First by a table of what stands on signs all over the world: that is exact, and takes no time. Then by a small translator
for that one language, which is fetched when a sign in it is first met. What is neither in the table nor translated with some
certainty is left as it is: a wrong translation is worse than none, and many a name means nothing.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple, Optional

import numpy as np

from .. import quiet
from . import scripts

log = logging.getLogger("aurelia.mind")

NAMES = {"pt": "Portuguese", "es": "Spanish", "ca": "Catalan", "fr": "French", "it": "Italian", "ro": "Romanian", "de": "German", "nl": "Dutch", "zh": "Chinese", "ja": "Japanese", "ko": "Korean",
         "ru": "Russian", "uk": "Ukrainian", "pl": "Polish", "cs": "Czech", "hu": "Hungarian", "tr": "Turkish", "ar": "Arabic", "vi": "Vietnamese", "th": "Thai", "sv": "Swedish", "fi": "Finnish",
         "el": "Greek", "fa": "Persian", "ur": "Urdu", "sl": "Slovenian", "hr": "Croatian", "sr": "Serbian", "sk": "Slovak", "bg": "Bulgarian", "da": "Danish", "no": "Norwegian", "he": "Hebrew"}
#: Which translator knows it. For the others there is the table alone.
TRANSLATOR = {**dict.fromkeys(("pt", "es", "ca", "fr", "it", "ro"), "ROMANCE"), **{one: one for one in ("de", "nl", "zh", "ja", "ko", "ru", "uk", "pl", "cs", "hu", "tr", "ar", "vi", "th", "sv", "fi")}}
#: What is spoken where, the first the likeliest on a sign.
SPOKEN = {"PT": "pt", "BR": "pt", "AO": "pt", "MZ": "pt", "ES": "es ca", "MX": "es", "AR": "es", "CO": "es", "CL": "es", "PE": "es", "EC": "es", "UY": "es", "CU": "es", "BO": "es", "PY": "es", "VE": "es", "CR": "es",
          "PA": "es", "GT": "es", "DO": "es", "FR": "fr", "MC": "fr", "SN": "fr", "CI": "fr", "BE": "nl fr", "LU": "fr de", "CH": "de fr it", "IT": "it", "SM": "it", "VA": "it", "RO": "ro", "MD": "ro ru", "DE": "de",
          "AT": "de", "LI": "de", "NL": "nl", "CN": "zh", "TW": "zh", "HK": "zh", "MO": "zh pt", "JP": "ja", "KR": "ko", "RU": "ru", "BY": "ru", "KZ": "ru", "KG": "ru", "UA": "uk ru", "PL": "pl", "CZ": "cs", "SK": "sk cs",
          "HU": "hu", "TR": "tr", "MA": "ar fr", "TN": "ar fr", "DZ": "ar fr", "EG": "ar", "SA": "ar", "AE": "ar", "JO": "ar", "LB": "ar fr", "QA": "ar", "KW": "ar", "OM": "ar", "IQ": "ar", "VN": "vi", "TH": "th",
          "SE": "sv", "FI": "fi sv", "GR": "el", "CY": "el tr", "SI": "sl", "HR": "hr", "BA": "hr", "RS": "sr", "ME": "sr", "MK": "sr", "BG": "bg", "DK": "da", "NO": "no", "IL": "he ar", "AD": "ca es",
          "IR": "fa", "AF": "fa", "PK": "ur", "SY": "ar", "YE": "ar", "LY": "ar fr", "SD": "ar", "PS": "ar he", "BH": "ar", "MR": "ar fr"}
#: The reader for the letters of a country, where the one she has knows them badly or not at all.
READER = {**dict.fromkeys(("pt", "es", "ca", "fr", "it", "ro", "de", "nl", "pl", "cs", "sk", "hu", "tr", "vi", "sv", "fi", "da", "no", "sl", "hr"), "latin"), **dict.fromkeys(("ru", "uk"), "eslav"),
          **dict.fromkeys(("bg", "sr"), "cyrillic"), "el": "greek", "ko": "korean", "th": "thai", **dict.fromkeys(("ar", "fa", "ur"), "arabic")}
#: Letters that only one language of a table has, or that tell it well enough.
_LETTERS = (("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7af]"), ("zh", r"[\u4e00-\u9fff]"), ("th", r"[\u0e00-\u0e7f]"), ("he", r"[\u0590-\u05ff]"), ("ur", r"[ٹڈڑںے]"), ("fa", r"[پچژگ]"), ("ar", r"[\u0600-\u06ff]"), ("el", r"[\u0370-\u03ff]"),
            ("uk", r"[іїєґІЇЄҐ]"), ("ru", r"[\u0400-\u04ff]"), ("vi", r"[ạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹđĐơưƠƯ]"), ("de", r"ß"), ("pt", r"[ãõÃÕ]|ção\b|ções\b"), ("tr", r"[ğĞıİ]"), ("pl", r"[łŁąęśźż]"), ("cs", r"[řŘěĚů]"), ("hu", r"[őűŐŰ]"), ("ro", r"[țșȚȘ]"), ("es", r"[ñÑ¿¡]"))
#: Small words that hardly stand in another language's signs.
_WORDS = (("es", "el los las del al una con para y sin"), ("pt", "do da dos das em ao à aos uma não com para os"), ("fr", "le les des du au aux une et sur chez pour avec sans"), ("it", "il gli dei della delle degli di per con e al"),
          ("de", "der die das und im am zum zur für nicht mit von ein eine kein bitte"), ("nl", "het een van voor niet met geen op naar"), ("ca", "els amb"), ("sl", "je za na v ter"), ("pl", "na do nie w z dla i"), ("cs", "na pro není do s"))
_SMALL = frozenset(word for _, small in _WORDS for word in small.split())
ENGLISH = frozenset("""the and of for to in on at with is are no not open closed street road shop store sale entrance exit parking please this that your our you we from by all free only new best now here welcome
                       tickets ticket inside outside tour tours tourist sightseeing official bus tramcar car hire rent sale coffee breakfast lunch dinner food drinks drink beer wine burger burgers
                       house room rooms history historical premium since hills old town city center centre beach gifts gift souvenirs fashion life day""".split())
_STREET = re.compile(r"[\u4e00-\u9fff]{1,6}[路街巷弄道](?:[一二三四五六七八九十\d]+[段號号巷弄])*")
#: So well must a sign be read before a whole sentence is made of it: of half a word a translator makes something that was never written.
READ_WELL = 0.93
#: Arabic is read less surely, and one dot more or less is another word.
READ_ARABIC = 0.8
#: So sure must a translator be of each piece of what it says, on average, as a logarithm. Of 50 signs those below were wrong more often than right.
LEAST = -0.95


class Said(NamedTuple):
    english: str
    tongue: str                     # "pt"
    exact: bool                     # from the table, and not from a translator

    @property
    def language(self) -> str:
        return NAMES.get(self.tongue, "")


def plain(text: str) -> str:
    """For comparing: small letters, single spaces, without marks at the ends."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).lower().replace("’", "'")).strip(" .,;:!?¡¿\"'()[]-–—·•*|/\\")


def bare(text: str) -> str:
    """The same without accents: the reader often misses them, and capitals often go without. Other scripts keep theirs: they are letters of their own."""
    return "".join(c for c in unicodedata.normalize("NFD", scripts.folded(plain(text))) if not ("\u0300" <= c <= "\u036f")).replace("ß", "ss").replace("ł", "l").replace("ø", "o").replace("ı", "i").replace("đ", "d")


#: Chinese in the short way of writing, and Japanese in its own, and next to each the full form: a reader gives all of them mixed in one word.
_SHORT = ("丢丟两兩临臨个個丸丸为為业業东東丝絲严嚴丰豐书書买買乱亂于於亏虧云雲产產亲親亿億从從仓倉仅僅价價众眾优優伙夥会會伞傘传傳伤傷余餘俩倆倂併债債倾傾偿償儿兒党黨兰蘭关關兴興养養兽獸内內冈岡写寫军軍农農冯馮冲沖决決况況冻凍净淨减減凉涼几幾凤鳳凭憑击擊划劃刘劉则則刚剛创創"
          "别別制製剧劇剂劑剑劍办辦务務动動励勵劳勞势勢勋勳区區医醫华華协協单單卖賣卢盧卤滷鹵滷鲁魯卫衛却卻厂廠厅廳历歷压壓厌厭厕廁厨廚县縣参參双雙发發变變号號叶葉叹嘆听聽启啟吴吳员員呜嗚咏詠咸鹹响響哑啞唤喚团團园園围圍国國图圖圆圓圣聖场場坏壞块塊坚堅坛壇坝壩坟墳坠墜垃垃垄壟埙塤壮壯声聲壳殼处處备備复復头頭夹夾夺奪奋奮奖獎妆妝妇婦妈媽"
          "娱娛婴嬰孙孫学學宁寧宝寶实實宠寵审審宪憲宫宮宽寬宾賓对對寻尋导導寿壽将將尔爾尘塵尝嘗层層属屬岁歲岛島岭嶺币幣师師帅帥带帶帐帳帮幫广廣庄莊庆慶库庫应應庙廟开開异異弃棄张張弥彌弯彎弹彈归歸录錄彦彥彻徹径徑御御忆憶忧憂怀懷态態总總恋戀恶惡恼惱悬懸惊驚惨慘惯慣戏戲战戰户戶扑撲执執扩擴扫掃扬揚抚撫抛拋护護报報担擔拥擁择擇挂掛挤擠挥揮损損换換据據"
          "掳擄掷擲揽攬搅攪摄攝摊攤撑撐敌敵数數斋齋断斷无無旧舊时時旷曠昼晝显顯晒曬晓曉暂暫术術机機杀殺杂雜权權杨楊条條来來极極构構枪槍柜櫃柠檸标標栈棧栋棟栏欄树樹样樣桥橋桧檜检檢楼樓横橫欢歡欧歐残殘毕畢气氣汇匯汉漢汤湯沟溝沧滄泪淚泽澤洁潔洒灑浅淺浆漿济濟浓濃涂塗涛濤润潤涨漲渔漁温溫湾灣湿濕满滿滚滾滨濱滩灘潇瀟灭滅灯燈灵靈炉爐点點炼煉烁爍烂爛烟煙"
          "烦煩烧燒热熱爱愛爷爺牵牽犹猶狮獅独獨狭狹猎獵猪豬猫貓献獻玛瑪环環现現珐琺琼瓊电電画畫畅暢疗療疯瘋痒癢瘦瘦皱皺盐鹽监監盖蓋盘盤着著矿礦码碼砖磚础礎确確碍礙礼禮祸禍禄祿离離种種积積称稱稳穩穷窮窗窗竞競笔筆笼籠筑築签簽简簡篮籃类類粤粵粮糧糁糝紧緊红紅纤纖约約级級纪紀纯純纱紗纲綱纳納纵縱纸紙纹紋纺紡线線练練组組细細织織终終绍紹经經结結绕繞绘繪给給"
          "络絡绝絕统統绢絹绣繡继繼绩績绪緒续續绿綠维維综綜缘緣编編缤繽缩縮网網罗羅罚罰职職联聯肃肅肠腸肤膚肾腎肿腫胀脹胁脅胜勝胶膠脏髒脐臍脑腦脚腳脸臉腊臘腻膩舰艦艳豔艺藝节節芦蘆苏蘇苹蘋范範茧繭荐薦荣榮药藥莱萊莲蓮获獲莺鶯营營萧蕭萨薩葱蔥蒋蔣蓝藍蔷薔虽雖虾蝦蚀蝕蚁蟻蚝蠔蚂螞蛎蠣蛮蠻蜡蠟蝇蠅衔銜补補装裝袜襪见見观觀规規视視览覽觉覺触觸订訂认認讨討让讓训訓议議"
          "记記讲講许許论論设設访訪证證评評识識诉訴词詞译譯试試诗詩诚誠话話询詢该該详詳语語误誤说說请請诸諸诺諾读讀课課谁誰调調谈談谊誼谋謀谢謝谱譜贝貝负負财財责責贤賢败敗货貨质質贩販贪貪购購贮貯贯貫贴貼贵貴贷貸贸貿费費贺賀赁賃资資赌賭赏賞赐賜赔賠赖賴赛賽赞贊赠贈赢贏赵趙赶趕跃躍践踐车車轨軌转轉轮輪软軟轻輕载載较較辆輛辉輝输輸辣辣边邊达達过過迈邁运運还還这這进進远遠"
          "连連迟遲适適选選递遞逻邏遗遺邓鄧邮郵邻鄰郑鄭酱醬酿釀释釋针針钓釣钟鐘钢鋼钥鑰钱錢钻鑽铁鐵铃鈴铅鉛铜銅铝鋁银銀铺鋪舖鋪链鏈销銷锁鎖锅鍋锋鋒锦錦键鍵镇鎮镜鏡长長门門闪閃闭閉问問闲閒间間闷悶闸閘闹鬧闻聞阁閣阅閱阔闊队隊阳陽阴陰阵陣阶階际際陆陸陈陳险險随隨隐隱难難雏雛雾霧霉黴韩韓页頁顶頂项項顺順须須顾顧顿頓预預领領频頻颐頤题題颜顏额額风風飞飛饥飢"
          "饭飯饮飲饰飾饱飽饲飼饺餃饼餅饿餓馅餡馆館馄餛馍饃馒饅饨飩马馬驱驅驴驢驶駛驻駐骄驕验驗骑騎骨骨鱼魚鱿魷鲍鮑鲜鮮鲤鯉鲨鯊鲫鯽鲷鯛鳄鱷鳗鰻鸟鳥鸡雞鷄雞鸭鴨鸥鷗鸳鴛鸽鴿鸿鴻鹅鵝鹤鶴鹰鷹麦麥麸麩黄黃齐齊齿齒龙龍龟龜"
          "台臺鶏雞焼燒麺麵鉄鐵薬藥広廣駅驛円圓塩鹽売賣営營関關鉱礦県縣浜濱観觀覧覽図圖氷冰黒黑温溫軽輕転轉帰歸経經値值楽樂歯齒戸戶髪髮辺邊対對労勞両兩処處蔵藏酔醉餠餅飮飲面麵只隻")
_FULL = str.maketrans(dict(zip(_SHORT[::2], _SHORT[1::2])))


def one_way(text: str) -> str:
    """Chinese written one way, for comparing: 鸡, 鶏 and 雞 are one letter on three signs."""
    return text.translate(_FULL)


class Word(NamedTuple):
    english: str
    about: str                      # what it is, for who has never had it
    sort: str                       # DISH, PLACE, MOD, SAY or TOWN


DISH, PLACE, MOD, SAY, TOWN = "dish", "place", "mod", "say", "town"
#: Written without gaps between the words.
_GAPLESS = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0e7f]")


def _rows(name: str) -> Any:
    """English, what it is, its sort and the words of it, line by line of a list."""
    sort = ""
    for line in (Path(__file__).parent.parent / "data" / name).read_text(encoding="utf-8").splitlines():
        if head := re.fullmatch(r"\[(\w+)\]", line):
            sort = head[1]
        elif not line.startswith("#") and " = " in line:
            english, others = line.split(" = ", 1)
            english, _, about = (part.strip() for part in english.partition(" ;"))
            yield english, about, sort, [one.strip() for one in others.split("|") if one.strip()]


@lru_cache(1)
def words() -> dict[str, Word]:
    """What stands on stalls, shops and public signs, by the word as it is compared."""
    out: dict[str, Word] = {}
    for english, about, sort, others in _rows("stallwords.txt"):
        for one in others:
            out.setdefault(one_way(plain(one)), Word(english, about, sort))
            if len(one) > 5 and (without := bare(one)) not in ENGLISH:          # "đẩy" without its marks is an English word, and another
                out.setdefault(without, Word(english, about, sort))
    return out


@lru_cache(1)
def table() -> dict[str, str]:
    out: dict[str, str] = {key: word.english for key, word in words().items() if word.sort in (DISH, PLACE, SAY)}
    for english, _, _, others in _rows("signwords.txt"):
        for one in others:
            for key in (one_way(plain(one)), one_way(bare(one))):
                if key and key != english.lower():
                    out.setdefault(key, english)
    return out


def script(text: str) -> str:
    """The language its letters give away, or nothing."""
    return next((tongue for tongue, letters in _LETTERS if re.search(letters, text)), "")


def tongue(text: str, land: str = "") -> str:
    """Which language a sign is in: by its letters, by its small words, and by where it stands. Nothing for English, or when it cannot be told."""
    spoken = SPOKEN.get(land, "").split()
    if found := script(text):
        if found in ("ru", "uk") and spoken and spoken[0] in ("bg", "sr", "uk"):
            return spoken[0]
        if found in ("ar", "fa", "ur") and (here := next((one for one in spoken if one in ("ar", "fa", "ur")), "")):
            return here                         # they share their letters, and a reader takes one form for the other
        if found == "zh" and "ja" in spoken:
            return "ja"
        return found
    words = plain(text).split()
    if sum(word in ENGLISH for word in words) >= max(1, len(words) // 4) and not any(word in small.split() for _, small in _WORDS for word in words):
        return ""
    best, most = "", 0
    for one, small in _WORDS:
        hits = sum(word in small.split() for word in words)
        if hits > most or hits == most and hits and one in spoken:
            best, most = one, hits
    if best and (best in spoken or len(words) >= 3 and (spoken or _told_by(best, words, text, land))):
        return best if best in spoken or not spoken else spoken[0]
    return spoken[0] if spoken else ""


#: Small words of other languages that are English words as well: one of them alone tells nothing.
_ALSO_ENGLISH = frozenset("do no die per sin van met op am im con pro dos del los las al il z w v i e o s a".split())


def _told_by(one: str, words: list[str], text: str, land: str) -> bool:
    """Whether a sign tells its language by itself, where nobody would expect that one: two of its small words, or one that is no English word
    beside a letter English has not. "DO NOT ENTER" in New York was taken for Czech, and a translator of 117 MB fetched for it."""
    small = next(small for name, small in _WORDS if name == one).split()
    hits = {word for word in words if word in small and word not in _ALSO_ENGLISH}
    return len(hits) >= 2 or bool(hits) and (not land or any(len(word) >= 3 for word in hits) or bool(re.search(r"[À-ɏ]", text)))


_OWN_LETTERS = {"zh", "ja", "ko", "th", "ar", "fa", "ur", "he", "ru", "uk", "bg", "el", "hi", "ka", "hy"}


def only_by_place(text: str, tongue_: str) -> bool:
    """Whether that language was told by the country alone, and its letters are others: "NA CARG" on an aircraft in Taiwan is no Chinese.
    Translators make words up out of such a piece: "Nacarg"."""
    return tongue_ in _OWN_LETTERS and not script(text)


#: Letters a stroke or two apart, which a reading from a moving picture takes for each other: only words the table knows are looked for with them.
_ALIKE = str.maketrans("童意平千于孑電國瑰瑚璃九陽湯奧興士入租稚難雄維雅熊插撒檀兔充克", "章章干干子子丸圈塊塊塊丸腸腸臭臭土人粗雞雞雞雞雞魚滷攤檯丸丸丸")


def _looks(text: str) -> str:
    return one_way(text).translate(_ALIKE)


@lru_cache(maxsize=1)
def _by_looks() -> dict[str, str]:
    """The table's Chinese and Japanese words of three letters and more, with letters that look alike written as one."""
    return {_looks(key): english for key, english in table().items() if len(key) >= 3 and re.search(r"[\u4e00-\u9fff]", key)}


@lru_cache(maxsize=1)
def _by_strokes() -> dict[str, str]:
    """The table's Arabic and Persian words of five letters and more by their strokes alone: in a moving picture the dots go first. Those that
    become one that way, and do not mean the same, are left out."""
    out: dict[str, str] = {}
    for key, english in table().items():
        if len(re.findall(r"[\u0620-\u06d3]", key)) >= 5:
            strokes = scripts.without_dots(key)
            out[strokes] = english if out.get(strokes, english) == english else ""
    return {strokes: english for strokes, english in out.items() if english}


def ordinary(text: str) -> bool:
    """A word any street has, such as a dish or "Exit", and no name: by it nothing can be found on a map."""
    said = plain(text)
    if one_way(said) in table() or script(text) in ("ar", "fa", "ur") and bare(text) in table() or said in {plain(meaning) for meaning in table().values()} or said.rstrip("s") in ("donut", "doughnut"):
        return True
    if not _GAPLESS.search(text):
        return False
    read = taken_apart(text)
    return not read.name if read is not None else bool(by_table(text))


#: Family names a shop is called by, 王記: "Wang's".
_FAMILIES = dict(part.split(":") for part in ("王:Wang 李:Li 張:Zhang 劉:Liu 陳:Chen 楊:Yang 黃:Huang 趙:Zhao 吳:Wu 周:Zhou 徐:Xu 孫:Sun 馬:Ma 朱:Zhu 胡:Hu 郭:Guo 何:He 林:Lin 高:Gao 羅:Luo 鄭:Zheng 梁:Liang 謝:Xie 宋:Song "
                                              "唐:Tang 許:Xu 鄧:Deng 韓:Han 馮:Feng 曹:Cao 彭:Peng 曾:Zeng 蕭:Xiao 田:Tian 董:Dong 潘:Pan 袁:Yuan 蔡:Cai 蔣:Jiang 余:Yu 杜:Du 葉:Ye 程:Cheng 魏:Wei 蘇:Su 呂:Lu 丁:Ding 沈:Shen 盧:Lu 姚:Yao "
                                              "鍾:Zhong 姜:Jiang 崔:Cui 譚:Tan 陸:Lu 范:Fan 廖:Liao 石:Shi 金:Jin 賴:Lai 邱:Qiu 江:Jiang 洪:Hong 詹:Zhan 游:You 施:Shi 翁:Weng 簡:Jian 柯:Ke").split())


#: Written large in the middle of a sentence too.
_PROPER = re.compile(r"(?:Japanese|Korean|Thai|Chinese|Sichuan|Cantonese)\b")


class Apart(NamedTuple):
    """A sign written without gaps, as the words it is made of."""

    english: str
    word: Optional[Word]            # what is sold, or what sort of place it is
    name: str                       # whose it is, as it stands there; nothing where it is anybody's
    called: str                     # the same in English, where that can be told: "Wu's", "Little Shanghai"


def _names(text: str) -> tuple[str, str]:
    """A name before a dish, and how one says it: 吳記 is "Wu's". Nothing for the second where it is not known."""
    text = one_way(text)
    if len(text) == 2 and text[1] == "記" and text[0] in _FAMILIES:
        return text, f"{_FAMILIES[text[0]]}'s"
    town = words().get(text[1:])
    if town is not None and town.sort == TOWN and text[0] in "小老新大":
        return text, f"{dict(zip('小老新大', ('Little', 'Old', 'New', 'Great')))[text[0]]} {town.english}"
    return text, ""


@lru_cache(512)
def taken_apart(text: str) -> Optional[Apart]:
    """小上海香酥雞 is a name, and crispy fried chicken: a translator made one sentence of both. None when more than a name at the front is unknown."""
    own = re.sub(r"[\s·・、,，。.!！~\-]", "", plain(text))
    flat = one_way(own)
    if not 2 <= len(flat) <= 16 or not _GAPLESS.search(flat):
        return None
    known, n = words(), len(flat)
    if flat not in known and (near := next((word for key, word in known.items() if len(key) >= 3 and word.sort == DISH and _looks(key) == _looks(flat)), None)):
        return Apart(near.english, near, "", "")        # one letter misread
    if _names(flat)[1]:
        return Apart(_names(flat)[1], None, own, _names(flat)[1])
    # The fewest pieces, from the back: what it is stands at the end, and whose it is at the front.
    best: list[Optional[tuple[int, list[tuple[str, Word]]]]] = [None] * n + [(0, [])]
    for at in range(n - 1, -1, -1):
        for to in range(min(n, at + 10), at, -1):
            word, after = known.get(flat[at:to]), best[to]
            if after is None or word is None or to - at == 1 and re.match(r"[\uac00-\ud7af]", flat[at]):
                continue
            if word.sort == SAY and not (at == 0 and to == n):
                continue                        # a whole sentence of its own
            if word.sort == PLACE and to < n and after[1][0][1].sort != PLACE:
                continue                        # 茶店長, the keeper of the shop
            if best[at] is None or after[0] + 1 < best[at][0]:
                best[at] = after[0] + 1, [(flat[at:to], word), *after[1]]
    start = next((at for at in range(n) if best[at] is not None and sum(len(piece) for piece, _ in best[at][1]) >= 2), None)
    if start is None or start > 6:
        return None
    pieces = best[start][1]
    name, called = flat[:start], ""
    if name and not _GAPLESS.search(name):
        name = ""                               # a mark beside the letters, read as a figure
    if name:
        # Of the letters before it, a family's 記 or a town that somebody is called after belong to the name.
        name, called = _names(name)
    elif len(pieces) > 1 and len(pieces[0][0]) + len(pieces[1][0]) > 2 and pieces[0][0] in ("小", "老", "新", "大") and pieces[1][1].sort == TOWN:
        name, called = _names(pieces[0][0] + pieces[1][0])
        pieces = pieces[2:]
    if start and len(flat) > start and pieces and pieces[0][1].sort == TOWN and flat[start - 1] in "小老新大":
        name, called = _names(flat[:start] + pieces[0][0])
        pieces = pieces[1:]
    if not pieces:
        return Apart(called, None, own[:len(name)], called) if called else None
    sold = next((word for _, word in reversed(pieces) if word.sort == DISH), None) or next((word for _, word in reversed(pieces) if word.sort == PLACE), None)
    if name and sold is None:
        return None                             # a name, and "garlic": that is no stall
    said = ""
    for _, word in pieces:
        if word.sort == MOD and sold is not None and word.english.split()[-1] == sold.english.split()[0].lower():
            continue                            # "freshly fried fried ribs"
        if word is sold and said.endswith(f"-{word.english.split()[0].lower()}") and " " in word.english:
            word = word._replace(english=word.english.split(" ", 1)[1])        # "charcoal-grilled grilled squid"
        said += f" {word.english}" if word.sort in (MOD, TOWN) or not said or _PROPER.match(word.english) else f" {word.english[:1].lower()}{word.english[1:]}"
    said = said.strip()
    said = said[:1].upper() + said[1:]
    if not name and sold is not None and sold.sort == PLACE and any(word.sort == TOWN or word.sort == MOD and word.english[0].isupper() for _, word in pieces):
        name = own                              # a bank of a country's name is one bank, and noodles of a town's name are not
    return Apart(said, sold, own[:len(name)], called)       # as it stands there, and not as it is compared


def cut_off(text: str) -> Optional[Apart]:
    """The same of a sign whose last letter is cut through by the edge of the picture or by somebody's head, and was read as another."""
    flat = one_way(re.sub(r"\s", "", plain(text)))
    one = taken_apart(flat[:-1]) if len(flat) > 4 else None
    return one if one is not None and one.word is not None and len(flat) - 1 - len(one.name) >= 4 else None


_UNITS = {"份": "portion", "盒": "box", "包": "bag", "杯": "cup", "碗": "bowl", "盤": "plate", "支": "piece", "枝": "piece", "串": "skewer", "個": "piece", "顆": "piece", "粒": "piece", "塊": "piece", "入": "piece", "隻": "piece", "條": "piece", "片": "slice", "斤": "jin (600 g)", "瓶": "bottle", "人": "person", "位": "person", "張": "ticket", "台斤": "jin (600 g)", "公斤": "kilo"}
_SIZES = {"小": "small", "中": "medium", "大": "large", "特大": "extra large", "特": "special"}
_COUNTS = {"一": "1", "二": "2", "兩": "2", "三": "3", "四": "4", "五": "5", "六": "6", "十": "10", "每": "1", "1": "1"}
_UNIT = "|".join(sorted(_UNITS, key=len, reverse=True))
_PRICED = re.compile(rf"(?:(?P<size>特大|特|小|中|大)(?P<what>{_UNIT})?)?[(（]?(?:(?P<many>\d{{1,3}})(?P<of>顆|粒|個|入|片|支|塊|串))?[)）]?[:：]?(?:(?P<count>[一二兩三四五六十每]|\d{{1,2}})(?P<unit>{_UNIT}))?[:：]?(?:NT)?\$?(?P<sum>\d{{1,5}})(?P<money>元|圓|塊|円|원)?(?:/(?P<per>{_UNIT}))?", re.IGNORECASE)
_MONEY = {"TW": "NT${}", "HK": "HK${}", "MO": "MOP${}", "SG": "S${}", "JP": "¥{}", "CN": "¥{}", "KR": "₩{}"}


def priced(text: str, land: str = "") -> str:
    """"一盒75元" is "NT$75 a box". Nothing when any part of it is something else than a price and what one gets for it."""
    out = []
    for part in filter(None, re.split(r"[·・、,，;；。\s]+(?=\D|$)", unicodedata.normalize("NFKC", text))):
        found = _PRICED.fullmatch(one_way(part).replace("圓", "元") if "円" not in part else part)
        if found is None or not (found["money"] or found["size"] and found["what"]):
            return ""
        how = "¥{}" if found["money"] == "円" else "₩{}" if found["money"] == "원" else _MONEY.get(land, "{} dollars or yuan" if land else "{} yuan")
        said = how.format(found["sum"])
        if unit := found["unit"] or found["per"]:
            many = _COUNTS.get(found["count"] or "1", found["count"])
            said += f" {'an' if _UNITS[unit][0] in 'aeiou' else 'a'} {_UNITS[unit]}" if many == "1" else f" for {many}"
        if found["size"]:
            what = f"{_SIZES[found['size']]} {_UNITS[found['what']] if found['what'] else 'one'}"
            said = f"{what}{f' of {found['many']}' if found['many'] else ''}: {said}"
        elif found["many"]:
            said = f"{found['many']} pieces: {said}"
        out.append(said)
    said = ", ".join(out)
    return said[:1].upper() + said[1:]


def by_table(text: str, land: str = "") -> str:
    """What the table says of it, whole or by its first and last words: "Farmácia Central" is a pharmacy called Central. "" when it is not in there."""
    known = table()
    for form in (one_way(plain(text)), plain(text), bare(text), one_way(plain(text).replace("ソ", "ン"))):         # the two letters are one stroke apart
        if form in known:
            return known[form]
    if _GAPLESS.search(text):                       # written without gaps: what sort of place it is stands at the end
        flat, price = re.fullmatch(r"(.*?)(\d*)", re.sub(r"\s", "", one_way(plain(text))), re.S).groups()       # "大份50": a price stands behind it
        if flat in known:
            return f"{known[flat]} {price}".strip()
        if cost := priced(text, land) or priced(re.sub(r"\s", "", text), land):
            return cost
        parts = [part for part in re.split(r"[·・、,，\s]+", plain(text)) if part]
        each = [one.english if (one := taken_apart(part)) else known.get(one_way(part), words()[one_way(part)].english if one_way(part) in words() else "") for part in parts]
        if each and 2 * sum(map(bool, each)) > len(each) and not price:         # a line of praise, of which one word may be misread: that is left out
            each = [one for one in each if one]
            return ", ".join([each[0], *(one[:1].lower() + one[1:] for one in each[1:])])
        if (dear := re.fullmatch(r"(\D{2,}?)(\d{1,5}[元円원])", flat)) and (what := by_table(dear[1], land)):
            return f"{what}: {priced(dear[2], land)}"
        if len(parts) == 1 and not price and (one := cut_off(text)) is not None:
            return one.english
        if len(parts) > 1:
            return ""                           # of a whole line the last word alone says something else
        long = max((key for key in known if len(key) >= 2 and flat.endswith(key) and not key.isascii()), key=len, default="")
        if long:
            return f"{known[long]} {price}".strip()
        looks = _looks(flat)                        # "童魚燒" is "章魚燒", misread: octopus balls, and no child
        near = max((key for key in _by_looks() if looks.endswith(key)), key=len, default="")
        return f"{_by_looks()[near]} {price}".strip() if near else ""
    said = bare(text).split()
    arabic = script(text) in ("ar", "fa", "ur")
    if arabic:                                      # what sort of place it is stands first, in short said: the vowels are not written
        flat = scripts.without_dots(" ".join(said))
        if flat in _by_strokes():
            return _by_strokes()[flat]
        part = next((many for many in range(min(4, len(said) - 1), 0, -1) if len(" ".join(said[:many])) >= 3 and (" ".join(said[:many]) in known or scripts.without_dots(" ".join(said[:many])) in _by_strokes())), 0)
        if not part or len(said) - part > 4:
            return ""
        first = " ".join(said[:part])
        return f"{known.get(first) or _by_strokes()[scripts.without_dots(first)]}: {' '.join(plain(text).split()[part:])}" if len(plain(text).split()) == len(said) else ""
    for many in range(min(4, len(said) - 1), 0, -1):
        for part, rest in ((said[:many], said[many:]), (said[-many:], said[:-many])):
            found = known.get(" ".join(part))
            if found and len(" ".join(part)) >= 5 and rest and len(rest) <= 4:
                left = plain(text).split()
                if (left[many] if part == said[:many] else left[-many - 1]) in _SMALL:
                    return found                    # "Museu do Azulejo": what follows belongs to the sentence, and is no name
                name = " ".join(left[many:] if part == said[:many] else left[:-many])
                return f"{found}: {name.title()}"
    return ""


def _half(text: str) -> bool:
    """魚燒 is what is to be seen of 章魚燒: by itself it was "fish burning". And 香酥 with a name before it is 香酥雞, and no soufflé."""
    flat = one_way(plain(text))
    if not 2 <= len(flat) <= 8 or flat in words():
        return False
    dishes = [key for key, word in words().items() if word.sort == DISH and len(key) >= 3]
    return len(flat) <= 3 and any(key.endswith(flat) for key in dishes) or any(key.startswith(flat[-2:]) for key in dishes if _GAPLESS.match(key))


@lru_cache(4096)
def cut_short(text: str) -> bool:
    """Whether one word by itself is the middle or the end of one she knows. A translator makes something of any letters, and is as sure
    of it: "TOGRAFI", of FOTOGRAFIA behind an awning, was "Tomatoes"."""
    word = bare(text)
    if not re.fullmatch(r"[a-z]{2,}", word) or word in table():
        return False
    return len(word) < 4 or any(word in known and len(known) > len(word) + 1 for known in table() if known.isalpha())


class Translator:
    """One language at a time is held, and let go when none was met for a while. Safe to use from any thread."""

    REST_S = 120.0

    def __init__(self, abilities: Any, threads: int = 2) -> None:
        self.abilities, self.threads = abilities, threads
        self._lock, self._held, self._used = threading.RLock(), None, 0.0
        self._known: dict[tuple[str, str], Optional[Said]] = {}
        self._met: dict[str, set[str]] = {}     # the signs in each language that is not expected where she is, until its translator is fetched

    def english(self, text: str, land: str = "", wait: bool = False, read: float = 1.0) -> Optional[Said]:
        """None when it is English already, a name, or not known well enough. ``read``: how well the lettering was read, up to 1. ``wait``: a translator that has to be fetched first is waited for."""
        tongue_ = tongue(text, land)
        if tongue_ in ("zh", "ja", "ko", "th") and re.search(r"[A-Za-z]{2}", text):
            own = " ".join(re.sub(r"[A-Za-z][A-Za-z0-9&.'’-]*", " ", text).split())     # the English beside it needs no translator, and spoils what it says
            if own != text and len(re.sub(r"[\W\d]", "", own)) >= 2:
                return self.english(own, land, wait, read)
        if (text, tongue_ or land) in self._known:
            return self._known[text, tongue_ or land]
        found = by_table(text, land)
        whole = plain(text) in table() or bare(text) in table()
        if found and not whole and ": " not in found and TRANSLATOR.get(tongue_) and script(text) not in ("zh", "ja", "ko", "th") and self.abilities.has(f"translate_{TRANSLATOR[tongue_].lower()}"):
            found = ""                              # a whole phrase, of which the table knows the first word: the translator does better
        if found and not (tongue_ == "" and land and land not in SPOKEN):
            said: Optional[Said] = Said(found, tongue_, True)
        elif tongue_ == "zh" and (_STREET.fullmatch(text) or _half(text)):
            return None                         # the name of a street is no sentence, nor is the end of a word whose beginning somebody stands before
        elif not tongue_ or tongue_ not in TRANSLATOR or only_by_place(text, tongue_) or len(re.sub(r"[\W\d]", "", text)) < 2:
            return None
        elif read < READ_WELL and script(text) not in ("zh", "ja", "ko", "th", "ar", "he") or read < READ_ARABIC and script(text) == "ar":
            return None
        elif read < READ_WELL and script(text) == "zh" and len(re.sub(r"\W", "", text)) <= 3:
            return None                         # with one of two letters misread it is another word: "hot kidney" was "boneless"
        elif not script(text) and cut_short(text):
            return None
        else:
            key = f"translate_{TRANSLATOR[tongue_].lower()}"
            if not wait and not self.abilities.has(key) and not script(text) and tongue_ not in SPOKEN.get(land, "").split():
                met = self._met.setdefault(tongue_, set())
                met.add(plain(text))
                if len(met) < 2:
                    return None                     # one sign alone may be misread: a translator is not fetched for it
            if not self.abilities.want(key, wait=wait):
                return None                         # it is on its way: this one is asked again
            try:
                english, sure = self._translate(key, plain(text).capitalize() if text.isupper() else text)
            except Exception:
                log.exception("A sign was not translated")
                return None
            english = english.strip(" .")
            stayed = [word for word in plain(english).split() if len(word) > 2 and word in plain(text).split()]
            good = sure >= LEAST and english and 2 * len(stayed) < len(plain(english).split()) and bare(english) != bare(text) and not re.search(r"(\b\w+\b)(\W+\1){2}|[♪♫]", english)      # it was taught with film subtitles, and hums when it has no idea
            if good and not script(text) and len(plain(text).split()) == 1:         # "Photoigrlf" is no English, and what it was made of no Spanish
                from .consensus import known
                good = all(known(word) for word in re.findall(r"[a-z]{3,}", english.lower()))
            said = Said(english[:1].upper() + english[1:], tongue_, False) if good else None
        if len(self._known) > 400:
            self._known.clear()
        self._known[text, tongue_ or land] = said
        return said

    def rest(self, after_s: Optional[float] = None) -> None:
        with self._lock:
            if self._held is not None and time.monotonic() - self._used >= (self.REST_S if after_s is None else after_s):
                self._held = None

    def _translate(self, key: str, text: str) -> tuple[str, float]:
        with self._lock:
            self._used = time.monotonic()
            if self._held is None or self._held.key != key:
                self._held = None                   # let go of first: two would be 250 MB
                self._held = _Net(key, self.abilities, self.threads)
            return self._held.say(text)


class _Net:
    """A Marian translator: an encoder, and a decoder that says one piece after the other, the four likeliest ways side by side."""

    MOST = 40

    def __init__(self, key: str, abilities: Any, threads: int) -> None:
        import onnxruntime
        from tokenizers import Tokenizer
        self.key = key
        made = json.loads(abilities.file(key, "tokenizer.json").read_text(encoding="utf-8"))
        if (made.get("normalizer") or {}).get("type") == "Precompiled" and not made["normalizer"].get("precompiled_charsmap"):
            made["normalizer"] = {"type": "NFKC"}           # the file has a gap there, which the library does not forgive
        self.pieces = Tokenizer.from_str(json.dumps(made))
        self.end, self.start = self.pieces.token_to_id("</s>"), self.pieces.token_to_id("<pad>")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.log_severity_level = 3
        read = lambda name: quiet.workers(lambda: onnxruntime.InferenceSession(str(abilities.file(key, name)), options, providers=["CPUExecutionProvider"]), quiet.LOWEST)      # noqa: E731
        self.encoder, self.decoder = read("encoder.onnx"), read("decoder.onnx")
        self.past = {one.name: (one.shape[1], one.shape[3]) for one in self.decoder.get_inputs() if "past" in one.name}
        self.out = [one.name.replace("present", "past_key_values") for one in self.decoder.get_outputs()][1:]

    def say(self, text: str, ways: int = 4) -> tuple[str, float]:
        ids = np.array([self.pieces.encode(text).ids[:96]], np.int64)
        mask = np.ones_like(ids)
        with quiet.counting():
            seen = self.encoder.run(None, {"input_ids": ids, "attention_mask": mask})[0]
            past = {name: np.zeros((1, heads, 0, wide), np.float32) for name, (heads, wide) in self.past.items()}
            live: list[tuple[float, list[int]]] = [(0.0, [self.start])]
            done: list[tuple[float, list[int]]] = []
            going = False
            for _ in range(self.MOST):
                n = len(live)
                logits, *now = self.decoder.run(None, {"input_ids": np.array([[said[-1]] for _, said in live], np.int64), "encoder_attention_mask": np.repeat(mask, n, 0),
                                                       "encoder_hidden_states": np.repeat(seen, n, 0), "use_cache_branch": np.array([going]), **past})
                odds = logits[:, -1].astype(np.float64)
                odds[:, self.start] = -1e9
                odds -= odds.max(1, keepdims=True)
                odds -= np.log(np.exp(odds).sum(1, keepdims=True))
                now_past = {name: past[name] if going and "encoder" in name else value for name, value in zip(self.out, now)}
                best = sorted(((live[way][0] + odds[way, k], way, int(k)) for way in range(n) for k in np.argpartition(-odds[way], ways)[:ways]), reverse=True)
                kept = []
                for score, way, k in best[:2 * ways]:
                    if k == self.end:
                        done.append((score / len(live[way][1]), live[way][1]))
                    elif len(kept) < ways:
                        kept.append((score, live[way][1] + [k], way))
                if len(done) >= ways or not kept:
                    break
                past = {name: value[[way for *_, way in kept]] for name, value in now_past.items()}
                live, going = [(score, said) for score, said, _ in kept], True
        score, said = max(done) if done else (live[0][0] / len(live[0][1]), live[0][1])
        return self.pieces.decode(said[1:]), float(score)

"""Staff roll text: the US strips' transcriptions (for the glyph set), the cast groups,
and the romanized JP names of layout D (ending credits with EN + JP names side by side).

Romanized JP credits cross-referenced with MobyGames
(https://www.mobygames.com/game/3860/valkyrie-profile/credits/playstation/) and IMDb
(https://www.imdb.com/title/tt0298590/fullcredits/), 2026-12-01. Given name first, as the US roll does.
"""
# Text of the US strips, 1-based like the game's tables (S24[i-1] = 24 px strip i).
S24 = """Cast|Megan Hollingshead|Veronica Taylor|Tara Jayne|Jimmy Zoppi|Eric Stuart|Rachael Lillis|Scottie Ray|Addie Blaustein|Ed Paul|Ken Gates|Kayzie Rogers|Kou Yoshinari|You Yoshinari|Daisuke Hiraki|Production-IG|Profile Project Team|Masaki Norimoto|Hiroshi Ogawa|Shigeru Ueki|Yoshiharu Miyake|Yuuichiro Kitao|Shinji Hirachi|Yukinori Yamaguchi|Yukihiro Yamaguchi|Kenichi Kanekura|Kouji Minagawa|Ryoui Shirakawa|Yoshiaki Inagaki|Atsuhiro Machida|Keiichi Asai|Miyuki Yamamoto|Akiko Kojima|Yukinori Masuda|Yasuko Sumiya|Eikou Sawamura|Masaaki Yamashima|Suguru Hisatomi|Naoyoshi Tachibana|Naoto Sasaki|Jun Satou|Michihiko Oshi|Kaori Tomita|Yasuhiko Shibuya|Nobuya Aoki|Kumiko Yoshioka|Mariko Kamiya|Kiyoka Tajima|Masayuki Matsushima|Mari Kimura|Mika Maeda|Noboru Kosuge|Tatsuo Sakemi|Takashi Toshima|Satoshi Yoshida|Riki Tanaka|Hiroyuki Suzuki|Motoi Sakuraba|Hiroya Hatsushiba|Yusaburou Simojou|Yoshiharu Gotanda|Localization service provided by iMagic.|Jeremy Blaustein|Nick Des Barres|Casey Loe|Kazuhiro Kawahara|TAJ Productions|Haruhiko Inada|Animation Staff|Jun Kawagoe|Kenta Tominaga|Kenta Tominaga|Atsushi Aono|Tetsuhito Saitou|Hiromi Maezawa|Takao Maki|Shinichi Miyamae|Satoshi Hirayama|Satoshi Hirayama|M.S.J.|Flying Dragon catoon coltd|Shinichi Tatsuta|Sanae Nakashima|Katsunori Kaneko|Yoshitomo Miura|M.S.J.|Flying Dragon catoon coltd|ReaTrick|Mitsuru Sugiura|Bic・Studio|Mieko Nakamura|Masami Hagiwara|Makiko Onagi|ReaTrick|Mitsuru Sugiura|Youichiro Kousaka|Daisuke Hiraki|ACTAS INC.|Enix America Inc. Staff|Mitsuru George Torii|John Laurence|Andrew Stein|Misuzu McMillan|Yuri Kato|Paul Handelman|Enix Staff|Shinji Futami|Hideki Yamamoto|Munehiro Osawa|Akira Namba|Rumi Yoshikawa|Hajime Kanie|Kouji Taguchi|Masaharu Katoragi|Tomoyoshi Osaki|Yutaka Tani|Kouji Takada|Saori Shibahara|Jun Toda|Toshihide Nomura|Yoken Furo|Hironobu Ishikawa|Hirokuni Matsuyama|Mari Shimada|Keiko Saiki|Tsutomu Yamada|Kazuo Kusakawa|Tatsuhiko Tsubota|Mika Sakai|Yoshitomi Ishida|Naoki Oishi|Takashi Kamimura|Yasuhito Suzuki|Kensuke Yokoyama|Hiroshi Kondo|Masashi Konno|Mika Endo|Kenichi Yamamoto|Teppei Kobayashi|Kazuhiro Nomura|Hiroshi Sato|Hideki Yoneyama|Teruhiko Hanawa|Kenjiro Kano|Noriko Nakanome|Takamasa Shiba|Yoshinori Yamagishi|Yukinobu Chida|Keiji Honda|Yasuhiro Fukushima|tri-Ace Inc.|Enix Corporation""".split("|")
S20 = """|Valkyrie/Lorenta|Freya/Jayle/Aelia|Llewelyn/Yumei/Shiho/Nanami|Kashell/Suo/Badrach|Grey/Lucian|Jelanda/Lyseria/Mystina|Janus/Jun|Arngrim/Lezard/Lawfer|Gandar/Belenus/Loki|Odin/Brahms|Iseria Queen|Character Designers|Production Coordinator|Production Assistance|Game Designer|Sacred Phase/Dungeon Designer|Lead Programmer|Battle System Programmers|(INATEC)|World Map Programmer|Scenario Programmers|Map Graphics|Character Graphics|(Infinity Gate Campany Inc.)|Music Composer|Sound Programmer|Sound Designer|Director|Localization service coordinated|Translators|Assistant|Recording Studio|Localization service produced|Staging|Character Designers|Picture Direction|Opening Picture|Ending Picture|Movie|Movie Check|Finishing|Inspection/Retake Management|Background/Art Work|Digital Photography|Production Duties|Director|Production|Localization Manager|Product Manager|Sales/Marketing Manager|Accounting/Credit Manager|Administrative Assistant|President|Marketing|Sales|Art Work|Quality Assurance Testers|Technical Support|Software Support|Assistant Producer|Producer|Executive Producers|President|Created by|Produced by""".split("|")
assert len(S24) == 152 and len(S20) == 66, (len(S24), len(S20))

# US cast role strip (20 px) -> characters, in strip order; the 24 px strip with the same index
# is the EN actor of the group.
GROUPS = [(2, ["Valkyrie", "Lorenta"]), (3, ["Freya", "Jayle", "Aelia"]),
          (4, ["Llewelyn", "Yumei", "Shiho", "Nanami"]), (5, ["Kashell", "Suo", "Badrach"]),
          (6, ["Grey", "Lucian"]), (7, ["Jelanda", "Lyseria", "Mystina"]), (8, ["Janus", "Jun"]),
          (9, ["Arngrim", "Lezard", "Lawfer"]), (10, ["Gandar", "Belenus", "Loki"]),
          (11, ["Odin", "Brahms"]), (12, ["Iseria Queen"])]

# US cast role strip (height 20) -> slash (start column, top row)
CUTS = {2: [(68, 3)], 3: [(49, 3), (103, 3)], 4: [(73, 3), (134, 3), (191, 3)], 5: [(61, 3), (103, 3)],
        6: [(42, 3)], 7: [(66, 3), (136, 3)], 8: [(51, 3)], 9: [(67, 3), (133, 3)], 10: [(61, 3), (137, 3)],
        11: [(40, 3)], 12: []}

JP_ACTOR = {  # character (US name) -> JP voice actor
    "Valkyrie": "Yumi Toma", "Freya": "Maria Kawamura", "Arngrim": "Hiroki Touchi",
    "Jelanda": "Kae Araki", "Lawfer": "Atsushi Naito", "Belenus": "Kazuhiro Nakata",
    "Llewelyn": "Daisuke Sakaguchi", "Kashell": "Tetsuya Iwanaga", "Janus": "Norio Wakamoto",
    "Nanami": "Natsumi Yanase", "Yumei": "Hiroko Emori", "Aelia": "Ai Orikasa",
    "Jun": "Masaya Onosaka", "Lyseria": "Kikuko Inoue", "Badrach": "Mitsuaki Hoshino",
    "Grey": "Tatsuya Nagatomo", "Lorenta": "Naoko Kouda", "Mystina": "Wakana Yamazaki",
    "Shiho": "Yuri Shiratori", "Jayle": "Urara Takano", "Suo": "Akimitsu Takase",
    "Gandar": "Mugihito", "Lucian": "Nozomu Sasaki", "Lezard": "Takehito Koyasu",
    "Brahms": "Kenji Nomura", "Loki": "Mitsuaki Madono", "Odin": "Shuuichi Ikeda",
    # not in the JP roll; IMDb credits Urara Takano (Jayle) with the Iseria Queen too
    "Iseria Queen": "Urara Takano",
}
# Staff: the JP names are the same people as the US roll; MobyGames spells a few differently.
STAFF_FIX = {"You Yoshinari": "Yo Yoshinari", "Kouji Minagawa": "Koji Minagawa",
             "Eikou Sawamura": "Eiko Sawamura", "Yusaburou Simojou": "Yusaburo Shimojyo",
             "Haruhiko Inada": "Haruhiko Inaba", "Masaharu Katoragi": "Masaharu Katsuragi"}

# JP-only voice recording crew (JP roll entries 0xb8..0xbf), not in the US roll.
# (role, [names], company); JP strip indices: role 16 px, names 20 px, company 16 px.
# Sources: Isao Kajitani - IMDb (recording director: Japanese voice recording);
# Seiji Sotomura, Akira Namiki, Midori Shimazawa - MobyGames (Baten Kaitos credits,
# Movie Television) / ANN; Masachika Nagai - AniBase only (reading of 利親 unconfirmed).
VOICE_CREW = [
    ("Sound Director", ["Isao Kajitani"], "(Movie Television)", 46, [79], 47),
    ("Recording Mixer", ["Masachika Nagai"], "(Movie Television Studio)", 48, [80], 49),
    ("Recording Assistants", ["Akira Namiki", "Seiji Sotomura"], None, 50, [81, 82], None),
    ("Sound Production Manager", ["Midori Shimazawa"], "(Movie Television)", 51, [83], 52),
]
VOICE_HEADING = "Japanese Voice Recording"

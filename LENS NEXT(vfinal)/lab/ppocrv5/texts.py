"""Textos da triagem multiescrita do PP-OCRv5 (lnx-bench-1, uso: TRIAGEM — não é validação com dados reais).

* O ground truth de cada amostra é exatamente a string renderizada (verificável por construção).
* Três partições DISJUNTAS: "A" (calibração de limiares do roteador), "B" (primeira triagem; depois de vista em
  2026-11-04 passou a ser DESENVOLVIMENTO, junto com A, no diagnóstico do roteador) e "C" (confirmação: textos novos,
  escritos depois da correção do roteador e usados uma única vez para medir). Nenhum limiar é ajustado em C.
* Frases: artigo 1 da Declaração Universal dos Direitos Humanos (texto livre da ONU, adaptado/abreviado), pangramas
  e frases cotidianas escritas para este teste. A naturalidade linguística não altera a métrica: o GT é o que foi
  renderizado.
* `expected` = chave do reconhecedor correto (ver src/lens_next/recognition/ppocrv5/manifest.py); None = escrita sem
  reconhecedor convencional oficial (comportamento observado, não suporte).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    id: str
    split: str           # "A" (calibração) | "B" (desenvolvimento) | "C" (confirmação)
    lang: str            # BCP-47
    script: str          # UAX #24
    expected: str | None  # reconhecedor esperado; None = sem suporte
    lines: tuple[str, ...]
    fonts: tuple[str, ...]
    direction: str = "ltr"
    line_scripts: tuple[str, ...] | None = None  # páginas mistas: reconhecedor esperado por linha


LATIN_FONTS = ("Arial", "Times New Roman")
INDIC_FONTS = ("Nirmala UI",)

_DATA: list[tuple[str, str, str | None, tuple[str, ...], dict[str, list[tuple[str, ...]]], str]] = [
    # lang, script, expected, fonts, {split: [lines...]}, direction
    ("pt", "Latin", "latin", LATIN_FONTS, {
        "A": [("A educação é a arma mais poderosa para mudar o mundo.", "Ação, coração e informação são palavras com til.")],
        "B": [("Todos os seres humanos nascem livres e iguais em dignidade.", "O relatório será entregue até sexta-feira, às 14h30."),
              ("Não há saber mais ou saber menos: há saberes diferentes.", "Preço total: R$ 1.234,56 (já com desconto de 15%).")],
    }, "ltr"),
    ("es", "Latin", "latin", LATIN_FONTS, {
        "A": [("El niño pequeño comió una manzana en el jardín.", "¿Dónde está la estación de tren más cercana?")],
        "B": [("Todos los seres humanos nacen libres e iguales en dignidad.", "La reunión comenzará a las 9:30 en la sala número 4."),
              ("El pingüino Wenceslao hizo kilómetros bajo exhaustiva lluvia.", "¡Qué alegría verte de nuevo después de tantos años!")],
    }, "ltr"),
    ("fr", "Latin", "latin", LATIN_FONTS, {
        "A": [("Le cœur a ses raisons que la raison ne connaît point.", "Où est passé l'été ? Il fait déjà froid.")],
        "B": [("Tous les êtres humains naissent libres et égaux en droits.", "Le musée ouvre à 10 h et ferme à 18 h, sauf le lundi."),
              ("Ça coûte 12,50 € par personne, boissons comprises.", "Voix ambiguë d'un cœur qui préfère les jattes de kiwis.")],
    }, "ltr"),
    ("de", "Latin", "latin", LATIN_FONTS, {
        "A": [("Falsches Üben von Xylophonmusik quält jeden größeren Zwerg.", "Die Straße ist heute wegen Bauarbeiten gesperrt.")],
        "B": [("Alle Menschen sind frei und gleich an Würde und Rechten geboren.", "Der Zug nach München fährt um 7:45 Uhr von Gleis 3.")],
    }, "ltr"),
    ("it", "Latin", "latin", LATIN_FONTS, {
        "A": [("Quel vituperabile xenofobo zelante assaggia il whisky.", "La città è più bella di sera, quando si accendono le luci.")],
        "B": [("Tutti gli esseri umani nascono liberi ed eguali in dignità.", "Il treno per Firenze parte alle 16:20 dal binario 5.")],
    }, "ltr"),
    ("pl", "Latin", "latin", LATIN_FONTS, {
        "A": [("Pchnąć w tę łódź jeża lub ośm skrzyń fig.", "Spotkanie odbędzie się we wtorek o godzinie 18:00.")],
        "B": [("Wszyscy ludzie rodzą się wolni i równi pod względem godności.", "Zażółć gęślą jaźń — to zdanie zawiera polskie znaki.")],
    }, "ltr"),
    ("tr", "Latin", "latin", LATIN_FONTS, {
        "A": [("Pijamalı hasta yağız şoföre çabucak güvendi.", "İstanbul'da hava bugün güneşli ve ılık.")],
        "B": [("Bütün insanlar hür, haysiyet ve haklar bakımından eşit doğarlar.", "Toplantı saat 15:00'te üçüncü katta yapılacak.")],
    }, "ltr"),
    ("vi", "Latin", "latin", LATIN_FONTS, {
        "A": [("Tiếng Việt có nhiều dấu thanh và chữ cái đặc biệt.", "Hà Nội là thủ đô của Việt Nam.")],
        "B": [("Tất cả mọi người sinh ra đều được tự do và bình đẳng.", "Chúng tôi sẽ gặp nhau vào lúc tám giờ sáng mai.")],
    }, "ltr"),
    ("cs", "Latin", "latin", LATIN_FONTS, {
        "B": [("Příliš žluťoučký kůň úpěl ďábelské ódy.", "Všichni lidé se rodí svobodní a sobě rovní.")],
    }, "ltr"),
    ("en", "Latin", "latin", LATIN_FONTS, {
        "A": [("The quick brown fox jumps over the lazy dog.", "Please submit the form before Friday, 5 p.m.")],
        "B": [("All human beings are born free and equal in dignity and rights.", "The meeting has been moved to Room 204 on the second floor.")],
    }, "ltr"),
    ("ru", "Cyrillic", "cyrillic", LATIN_FONTS, {
        "A": [("Съешь же ещё этих мягких французских булок, да выпей чаю.", "Поезд отправляется в 7:15 с третьего пути.")],
        "B": [("Все люди рождаются свободными и равными в своём достоинстве.", "Москва — столица России, крупнейший город страны."),
              ("В чащах юга жил бы цитрус? Да, но фальшивый экземпляр!", "Пожалуйста, закройте дверь, когда будете уходить.")],
    }, "ltr"),
    ("uk", "Cyrillic", "cyrillic", LATIN_FONTS, {
        "A": [("Чуєш їх, доцю, га? Кумедна ж ти, прощайся без ґольфів!", "Київ — столиця України.")],
        "B": [("Усі люди народжуються вільними і рівними у своїй гідності.", "Зустріч відбудеться у вівторок о десятій ранку.")],
    }, "ltr"),
    ("bg", "Cyrillic", "cyrillic", LATIN_FONTS, {
        "B": [("Всички хора се раждат свободни и равни по достойнство и права.", "София е столицата на България.")],
    }, "ltr"),
    ("sr", "Cyrillic", "cyrillic", LATIN_FONTS, {
        "B": [("Сва људска бића рађају се слободна и једнака у достојанству.", "Београд је главни град Србије.")],
    }, "ltr"),
    ("kk", "Cyrillic", "cyrillic", LATIN_FONTS, {
        "B": [("Барлық адамдар тумысынан азат және тең болып туады.", "Астана — Қазақстанның астанасы.")],
    }, "ltr"),
    ("mn", "Cyrillic", "cyrillic", LATIN_FONTS, {
        "B": [("Хүн бүр төрөхөөсөө эрх чөлөөтэй, адилхан нэр төртэй.", "Улаанбаатар бол Монгол улсын нийслэл.")],
    }, "ltr"),
    ("el", "Greek", "greek", LATIN_FONTS, {
        "A": [("Ξεσκεπάζω την ψυχοφθόρα βδελυγμία.", "Η Αθήνα είναι η πρωτεύουσα της Ελλάδας.")],
        "B": [("Όλοι οι άνθρωποι γεννιούνται ελεύθεροι και ίσοι στα δικαιώματα.", "Το τρένο αναχωρεί στις 8:30 από την πλατφόρμα 2."),
              ("Η γρήγορη καφέ αλεπού πηδάει πάνω από το τεμπέλικο σκυλί.", "Παρακαλώ κλείστε την πόρτα όταν φεύγετε.")],
    }, "ltr"),
    ("ar", "Arabic", "arabic", ("Arial", "Times New Roman"), {
        "A": [("يولد جميع الناس أحرارا متساوين في الكرامة والحقوق.", "القاهرة هي عاصمة جمهورية مصر العربية.")],
        "B": [("اللغة العربية من أكثر اللغات انتشارا في العالم.", "يبدأ الاجتماع في الساعة 10:30 صباحا."),
              ("مرحبا بكم في المكتبة الوطنية.", "سعر الكتاب 25 دينارا فقط.")],
    }, "rtl"),
    ("fa", "Arabic", "arabic", ("Arial", "Times New Roman"), {
        "B": [("تهران پایتخت ایران است.", "امروز هوا بسیار خوب است.")],
    }, "rtl"),
    ("ur", "Arabic", "arabic", ("Arial", "Times New Roman"), {
        "B": [("پاکستان کا دارالحکومت اسلام آباد ہے۔", "آج موسم بہت اچھا ہے۔")],
    }, "rtl"),
    ("hi", "Devanagari", "devanagari", INDIC_FONTS, {
        "A": [("सभी मनुष्यों को गौरव और अधिकारों के मामले में स्वतन्त्रता प्राप्त है।", "नई दिल्ली भारत की राजधानी है।")],
        "B": [("हिंदी भारत की सबसे अधिक बोली जाने वाली भाषा है।", "बैठक सुबह दस बजे शुरू होगी।"),
              ("कृपया जाते समय दरवाज़ा बंद कर दें।", "आज मौसम बहुत अच्छा है।")],
    }, "ltr"),
    ("mr", "Devanagari", "devanagari", INDIC_FONTS, {
        "B": [("मुंबई ही महाराष्ट्राची राजधानी आहे.", "सर्व माणसे जन्मतः स्वतंत्र आहेत.")],
    }, "ltr"),
    ("ne", "Devanagari", "devanagari", INDIC_FONTS, {
        "B": [("काठमाडौं नेपालको राजधानी हो।", "हामी भोलि बिहान भेट्नेछौं।")],
    }, "ltr"),
    ("ta", "Tamil", "tamil", INDIC_FONTS, {
        "A": [("எல்லா மனிதர்களும் சுதந்திரமாகவே பிறக்கின்றனர்.", "சென்னை தமிழ்நாட்டின் தலைநகரம் ஆகும்.")],
        "B": [("தமிழ் உலகின் மிகப் பழமையான மொழிகளில் ஒன்று.", "கூட்டம் காலை பத்து மணிக்கு தொடங்கும்.")],
    }, "ltr"),
    ("te", "Telugu", "telugu", INDIC_FONTS, {
        "A": [("మనుష్యులందరూ జన్మతః స్వతంత్రులు.", "హైదరాబాద్ తెలంగాణ రాజధాని.")],
        "B": [("తెలుగు భారతదేశంలో ఎక్కువగా మాట్లాడే భాషలలో ఒకటి.", "సమావేశం ఉదయం పది గంటలకు ప్రారంభమవుతుంది.")],
    }, "ltr"),
    ("th", "Thai", "thai", ("Leelawadee UI", "Tahoma"), {
        "A": [("มนุษย์ทั้งหลายเกิดมามีอิสระและเสมอภาคกันในเกียรติศักดิ์", "กรุงเทพมหานครเป็นเมืองหลวงของประเทศไทย")],
        "B": [("ภาษาไทยมีวรรณยุกต์ห้าเสียง", "การประชุมจะเริ่มเวลาสิบโมงเช้า")],
    }, "ltr"),
    ("ko", "Hangul", "korean", ("Malgun Gothic",), {
        "A": [("모든 인간은 태어날 때부터 자유로우며 그 존엄과 권리에 있어 동등하다.", "서울은 대한민국의 수도입니다.")],
        "B": [("다람쥐 헌 쳇바퀴에 타고파.", "회의는 오전 10시에 시작합니다."),
              ("한국어는 한글이라는 고유한 문자를 사용합니다.", "문을 닫고 나가 주세요.")],
    }, "ltr"),
    ("zh-Hans", "Han", "cjk", ("Microsoft YaHei", "SimSun"), {
        "A": [("人人生而自由，在尊严和权利上一律平等。", "北京是中华人民共和国的首都。")],
        "B": [("我们明天上午十点在图书馆见面。", "这本书的价格是二十五元。")],
    }, "ltr"),
    ("zh-Hant", "Han", "cjk", ("Microsoft JhengHei",), {
        "B": [("人人生而自由，在尊嚴和權利上一律平等。", "臺北是臺灣最大的城市之一。")],
    }, "ltr"),
    ("ja", "Han+Kana", "cjk", ("Yu Gothic", "MS Gothic"), {
        "A": [("すべての人間は、生まれながらにして自由である。", "東京は日本の首都です。")],
        "B": [("会議は午前十時に始まります。", "カタカナとひらがなと漢字を使います。")],
    }, "ltr"),
    # ---- escritas SEM reconhecedor convencional oficial (comportamento observado) ----
    ("he", "Hebrew", None, ("Arial",), {
        "A": [("כל בני האדם נולדו בני חורין ושווים בערכם.", "ירושלים היא עיר עתיקה.")],
        "B": [("תל אביב היא עיר על חוף הים.", "הפגישה תתחיל בשעה עשר בבוקר.")],
    }, "rtl"),
    ("bn", "Bengali", None, INDIC_FONTS, {
        "A": [("সমস্ত মানুষ স্বাধীনভাবে সমান মর্যাদা নিয়ে জন্মগ্রহণ করে।", "ঢাকা বাংলাদেশের রাজধানী।")],
        "B": [("বাংলা ভাষা বিশ্বের অন্যতম প্রধান ভাষা।", "আজ আবহাওয়া খুব ভালো।")],
    }, "ltr"),
    ("hy", "Armenian", None, ("Sylfaen",), {
        "A": [("Բոլոր մարդիկ ծնվում են ազատ ու հավասար։", "Երևանը Հայաստանի մայրաքաղաքն է։")],
        "B": [("Հայերենն ունի իր այբուբենը։", "Հանդիպումը կսկսվի առավոտյան ժամը տասին։")],
    }, "ltr"),
    ("ka", "Georgian", None, ("Sylfaen",), {
        "A": [("ყველა ადამიანი იბადება თავისუფალი და თანასწორი.", "თბილისი საქართველოს დედაქალაქია.")],
        "B": [("ქართულ ენას საკუთარი ანბანი აქვს.", "შეხვედრა დილის ათ საათზე დაიწყება.")],
    }, "ltr"),
    ("am", "Ethiopic", None, ("Ebrima",), {
        "A": [("የሰው ልጅ ሁሉ ሲወለድ ነጻና በክብርም እኩልነት ያለው ነው።", "አዲስ አበባ የኢትዮጵያ ዋና ከተማ ናት።")],
        "B": [("አማርኛ በግዕዝ ፊደል ይጻፋል።", "ስብሰባው ጠዋት በአራት ሰዓት ይጀምራል።")],
    }, "ltr"),
    ("km", "Khmer", None, ("Leelawadee UI",), {
        "A": [("មនុស្សទាំងអស់កើតមកមានសេរីភាព។", "ភ្នំពេញជារាជធានីនៃប្រទេសកម្ពុជា។")],
        "B": [("ភាសាខ្មែរមានអក្សរផ្ទាល់ខ្លួន។", "កិច្ចប្រជុំនឹងចាប់ផ្តើមនៅម៉ោងដប់ព្រឹក។")],
    }, "ltr"),
    ("lo", "Lao", None, ("Leelawadee UI",), {
        "A": [("ມະນຸດທຸກຄົນເກີດມາມີອິດສະຫຼະ.", "ວຽງຈັນແມ່ນນະຄອນຫຼວງຂອງລາວ.")],
        "B": [("ພາສາລາວມີຕົວອັກສອນຂອງຕົນເອງ.", "ກອງປະຊຸມຈະເລີ່ມເວລາສິບໂມງເຊົ້າ.")],
    }, "ltr"),
]

_MIXED = [
    ("mix-pt-ru", "B", "pt+ru", ("Relatório de viagem a Moscou em março.", "Москва — столица России, 2024 год.",
                                "O hotel ficava perto da praça principal."), ("latin", "cyrillic", "latin")),
    ("mix-en-el", "B", "en+el", ("Visitor information for the museum", "Η είσοδος είναι δωρεάν για παιδιά.",
                                "Opening hours: 9 a.m. to 5 p.m."), ("latin", "greek", "latin")),
    ("mix-ja-ko", "B", "ja+ko", ("東京から出発します。", "서울에 도착합니다.", "大阪は日本の大きな都市です。"), ("cjk", "korean", "cjk")),
    ("mix-ru-en-A", "A", "ru+en", ("Сегодня хорошая погода.", "The weather is nice today.", "Завтра будет дождь."),
     ("cyrillic", "latin", "cyrillic")),
]

_MIXED_FONTS = {"ja+ko": ("Malgun Gothic",), "hi+en": ("Nirmala UI",)}

# Partição C (confirmação). Frases novas, disjuntas de A e B; várias com algarismos e pontuação.
_DATA_C: dict[str, list[tuple[str, ...]]] = {
    "pt": [("O laboratório recebeu 48 amostras na quarta-feira.", "Atenção: não deixe a bagagem sem vigilância.",
            "A conferência discutiu ética, ciência e educação pública.")],
    "es": [("El museo abre de martes a domingo, de 10:00 a 19:00.", "Mañana lloverá en el norte del país.",
            "La biblioteca prestó más de 3.500 libros este año.")],
    "fr": [("La boulangerie ferme ses portes à 19 h 30.", "Les élèves ont réussi l'examen de géographie.",
            "Où avez-vous garé la voiture hier soir ?")],
    "de": [("Der Bäcker öffnet täglich um 6 Uhr morgens.", "Die Prüfung findet im großen Hörsaal statt.")],
    "it": [("La riunione è stata rinviata a giovedì prossimo.", "Il prezzo del biglietto è di 12 euro.")],
    "pl": [("Biblioteka miejska jest otwarta od poniedziałku do piątku.", "Proszę zamknąć okno przed wyjściem.")],
    "tr": [("Kütüphane hafta sonu saat 17:00'de kapanır.", "Öğrenciler sınav sonuçlarını çarşamba öğrenecek.")],
    "vi": [("Thư viện mở cửa từ thứ Hai đến thứ Sáu.", "Giá vé tàu là 150 nghìn đồng.")],
    "cs": [("Knihovna je otevřena každý všední den.", "Schůzka začne v devět hodin ráno.")],
    "en": [("The library will be closed on Monday, 3 March.", "Please keep your ticket until the end of the journey.",
            "Total amount due: $1,250.00")],
    "ru": [("Библиотека работает с девяти утра до восьми вечера.", "Стоимость билета составляет 350 рублей.",
            "Пожалуйста, не забудьте свои вещи в вагоне.")],
    "uk": [("Бібліотека відкрита щодня, крім неділі.", "Ціна квитка — 120 гривень.")],
    "bg": [("Музеят е отворен от вторник до неделя.", "Срещата ще започне в десет часа.")],
    "sr": [("Библиотека је отворена сваког радног дана.", "Састанак почиње у десет часова.")],
    "kk": [("Кітапхана жұмыс күндері ашық.", "Жиналыс сағат онда басталады.")],
    "mn": [("Номын сан ажлын өдрүүдэд нээлттэй.", "Хурал арван цагт эхэлнэ.")],
    "el": [("Η βιβλιοθήκη είναι ανοιχτή κάθε μέρα εκτός Κυριακής.", "Η τιμή του εισιτηρίου είναι 15 ευρώ.",
            "Παρακαλούμε κρατήστε το εισιτήριό σας.")],
    "ar": [("المكتبة مفتوحة من الأحد إلى الخميس.", "يرجى إغلاق الهاتف أثناء المحاضرة."),
           ("عدد الطلاب في الصف 30 طالبا.", "وصل القطار إلى المحطة متأخرا.")],
    "fa": [("کتابخانه از شنبه تا چهارشنبه باز است.", "لطفا در را ببندید.")],
    "ur": [("کتب خانہ ہفتے کے دن بند رہتا ہے۔", "براہ کرم دروازہ بند کر دیں۔")],
    "hi": [("पुस्तकालय सोमवार से शुक्रवार तक खुला रहता है।", "कृपया अपना टिकट संभाल कर रखें।"),
           ("रेलगाड़ी समय पर स्टेशन पहुँची।", "बच्चे बगीचे में खेल रहे हैं।")],
    "mr": [("ग्रंथालय सोमवार ते शुक्रवार उघडे असते.", "कृपया दार बंद करा.")],
    "ne": [("पुस्तकालय आइतबार बन्द रहन्छ।", "कृपया ढोका बन्द गर्नुहोस्।")],
    "ta": [("நூலகம் திங்கள் முதல் வெள்ளி வரை திறந்திருக்கும்.", "தயவுசெய்து கதவை மூடவும்.")],
    "te": [("గ్రంథాలయం సోమవారం నుండి శుక్రవారం వరకు తెరిచి ఉంటుంది.", "దయచేసి తలుపు మూసివేయండి.")],
    "th": [("ห้องสมุดเปิดทุกวันจันทร์ถึงวันศุกร์", "กรุณาปิดประตูก่อนออกจากห้อง"),
           ("รถไฟมาถึงสถานีตรงเวลา", "เด็กๆ กำลังเล่นอยู่ในสวน")],
    "ko": [("도서관은 월요일부터 금요일까지 문을 엽니다.", "표 가격은 15,000원입니다."),
           ("기차가 제시간에 역에 도착했습니다.", "아이들이 정원에서 놀고 있습니다.")],
    "zh-Hans": [("图书馆周一至周五开放。", "请在离开前关好窗户。")],
    "zh-Hant": [("圖書館週一至週五開放。", "請在離開前關好窗戶。")],
    "ja": [("図書館は月曜日から金曜日まで開いています。", "切符は大切に保管してください。")],
    "he": [("הספרייה פתוחה מיום ראשון עד יום חמישי.", "נא לסגור את הדלת.")],
    "bn": [("গ্রন্থাগার সোমবার থেকে শুক্রবার খোলা থাকে।", "দয়া করে দরজা বন্ধ করুন।")],
    "hy": [("Գրադարանը բաց է երկուշաբթիից ուրբաթ։", "Խնդրում ենք փակել դուռը։")],
    "ka": [("ბიბლიოთეკა ღიაა ორშაბათიდან პარასკევამდე.", "გთხოვთ, დახუროთ კარი.")],
    "am": [("ቤተ መጻሕፍቱ ከሰኞ እስከ ዓርብ ክፍት ነው።", "እባክዎ በሩን ይዝጉ።")],
    "km": [("បណ្ណាល័យបើកពីថ្ងៃច័ន្ទដល់ថ្ងៃសុក្រ។", "សូមបិទទ្វារ។")],
    "lo": [("ຫ້ອງສະໝຸດເປີດແຕ່ວັນຈັນຫາວັນສຸກ.", "ກະລຸນາປິດປະຕູ.")],
}

_MIXED_C = [
    ("mix-es-ru-C", "C", "es+ru", ("Informe del viaje a Kazán.", "Казань — столица Татарстана.",
                                  "El clima fue muy agradable."), ("latin", "cyrillic", "latin")),
    ("mix-en-ar-C", "C", "en+ar", ("Welcome to the library", "مرحبا بكم في المكتبة", "Opening hours: 9 to 5"),
     ("latin", "arabic", "latin")),
    ("mix-hi-en-C", "C", "hi+en", ("नमस्ते और स्वागत है।", "Welcome to the meeting.", "बैठक दस बजे शुरू होगी।"),
     ("devanagari", "latin", "devanagari")),
]


def samples() -> list[Sample]:
    out: list[Sample] = []
    for lang, script, expected, fonts, splits, direction in _DATA:
        for split, groups in {**splits, "C": _DATA_C.get(lang, [])}.items():
            for index, lines in enumerate(groups, start=1):
                out.append(Sample(f"{lang}-{split}{index}", split, lang, script, expected, lines, fonts, direction))
    for sample_id, split, lang, lines, line_scripts in (*_MIXED, *_MIXED_C):
        out.append(Sample(sample_id, split, lang, "Mixed", line_scripts[0], lines, _MIXED_FONTS.get(lang, ("Arial",)),
                          "ltr", line_scripts))
    return out

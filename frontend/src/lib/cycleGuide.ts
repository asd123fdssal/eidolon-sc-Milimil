/**
 * 周期页的讲解七块和「怎么算的」里的示意图（.scratch/cycle-page spec「讲解（七块）」）。
 * 纯数据：块的列表、每句的来源、示意图每格的标法；怎么排版在 `components/play/CycleGuide.tsx`。
 */

/** 一个来源：句末的小链接，新标签页打开。 */
export type GuideSource = { label: string; href: string };

/** 一句话和它的来源；来源不止一个时句末并列。 */
export type GuideSentence = { text: string; sources: GuideSource[] };

/** 一段：几句话，可以带一个小标题（「常见健康问题」的病名、「常见误区」的 ❌ 那条）。 */
export type GuidePart = { heading?: string; sentences: GuideSentence[] };

/** 一块：标题、开头一两句导语、下面几段；`hasDiagram` 时在导语后放示意图。 */
export type GuideBlock = { id: string; title: string; lead: string; parts: GuidePart[]; hasDiagram?: boolean };

/** 示意图一格的类别。 */
export type DiagramKind = "period" | "fertile" | "ovulation" | null;

const EXAMPLE_CYCLE = 28;
const EXAMPLE_PERIOD = 5;
/** 排卵日估作下次经期第一天往前数 14 天。 */
const BEFORE_NEXT = 14;
/** 易孕期：排卵日前 5 天到后 1 天。 */
const FERTILE_BEFORE = 5;
const FERTILE_AFTER = 1;

/** 示意图：以 28 天为例的一条横条，每格是第几天和它的类别。不代入任何一位的数据。 */
export function diagramDays(): { day: number; kind: DiagramKind }[] {
  const ovulation = EXAMPLE_CYCLE + 1 - BEFORE_NEXT;
  return Array.from({ length: EXAMPLE_CYCLE }, (_, i) => {
    const day = i + 1;
    if (day <= EXAMPLE_PERIOD) return { day, kind: "period" };
    if (day === ovulation) return { day, kind: "ovulation" };
    if (day >= ovulation - FERTILE_BEFORE && day <= ovulation + FERTILE_AFTER) return { day, kind: "fertile" };
    return { day, kind: null };
  });
}

const MSD = "https://www.msdmanuals.cn/home/women-s-health-issues";
const MSD_PRO = "https://www.msdmanuals.cn/professional/gynecology-and-obstetrics";
const MSD_BLEEDING = `${MSD}/menstrual-disorders-and-abnormal-uterine-bleeding`;

/** 讲解里用到的来源，标签是句末小链接的字。默沙东不注明的是大众版。 */
const SOURCES = {
  nhsFertility: { label: "NHS", href: "https://www.nhs.uk/conditions/periods/fertility-in-the-menstrual-cycle/" },
  nhsPeriods: { label: "NHS", href: "https://www.nhs.uk/conditions/periods/" },
  msdCycle: { label: "MSD 매뉴얼", href: `${MSD}/biology-of-the-female-reproductive-system/menstrual-cycle` },
  msdEndocrinology: {
    label: "MSD 매뉴얼 전문가용",
    href: `${MSD_PRO}/female-reproductive-endocrinology/female-reproductive-endocrinology`,
  },
  msdFertilityAwareness: {
    label: "MSD 매뉴얼 전문가용",
    href: `${MSD_PRO}/family-planning/fertility-awareness-based-methods-of-contraception`,
  },
  msdPuberty: { label: "MSD 매뉴얼", href: `${MSD}/biology-of-the-female-reproductive-system/puberty-in-girls` },
  msdPms: { label: "MSD 매뉴얼", href: `${MSD_BLEEDING}/premenstrual-syndrome-pms` },
  msdCramps: { label: "MSD 매뉴얼", href: `${MSD_BLEEDING}/menstrual-cramps` },
  msdAbsent: { label: "MSD 매뉴얼", href: `${MSD_BLEEDING}/absence-of-menstrual-periods` },
  msdAub: { label: "MSD 매뉴얼", href: `${MSD_BLEEDING}/abnormal-uterine-bleeding-aub` },
  msdVaginalBleeding: { label: "MSD 매뉴얼", href: `${MSD}/symptoms-of-gynecologic-disorders/vaginal-bleeding` },
  msdPelvicPain: { label: "MSD 매뉴얼", href: `${MSD}/symptoms-of-gynecologic-disorders/pelvic-pain-in-women` },
  msdPcos: { label: "MSD 매뉴얼", href: `${MSD_BLEEDING}/polyendocrine-metabolic-ovarian-syndrome-pmos` },
  msdEndometriosis: { label: "MSD 매뉴얼", href: `${MSD}/endometriosis/endometriosis` },
  msdFibroids: { label: "MSD 매뉴얼", href: `${MSD}/fibroids/uterine-fibroids` },
  msdOvarianCysts: {
    label: "MSD 매뉴얼",
    href: `${MSD}/miscellaneous-gynecologic-abnormalities/ovarian-cysts-and-other-benign-ovarian-masses`,
  },
  msdTorsion: { label: "MSD 매뉴얼", href: `${MSD}/miscellaneous-gynecologic-abnormalities/adnexal-torsion` },
  laplacePredictions: { label: "LAPLACE Cycles", href: "https://laplace.live/cycles/predictions?locale=en" },
  laplace: { label: "LAPLACE Cycles", href: "https://laplace.live/cycles" },
  laplaceOvu: { label: "LAPLACE", href: "https://laplace.live/ovu" },
  chinaAub: { label: "중국 진료 지침", href: "https://drugs.dxy.cn/pc/clinicalDecision/pdVhB3viFNd_kqK1A_KHR4g" },
  adolescentAub: { label: "중국 청소년 진료 합의문", href: "https://gocm.bmj.com/content/5/1/e000115" },
  acog: {
    label: "ACOG",
    href: "https://www.acog.org/clinical/guidance/committee-opinion/2015/12/menstruation-in-girls-and-adolescents-using-the-menstrual-cycle-as-a-vital-sign",
  },
  cmaPuberty: { label: "중화의학회", href: "https://www.cma.org.cn/art/2022/7/30/art_4584_46755.html" },
  cmaPremenstrual: { label: "중화의학회", href: "https://www.cma.org.cn/art/2022/12/19/art_4584_48741.html" },
  shaw: { label: "Shaw 종설", href: "https://pmc.ncbi.nlm.nih.gov/articles/PMC6570576/" },
  ma2023: { label: "Ma 2023", href: "https://doi.org/10.1007/s12519-023-00723-9" },
  bull2019: { label: "Bull 2019", href: "https://www.nature.com/articles/s41746-019-0152-7" },
  fehring2006: { label: "Fehring 2006", href: "https://epublications.marquette.edu/nursing_fac/11/" },
  wilcox2000: { label: "Wilcox 2000", href: "https://pmc.ncbi.nlm.nih.gov/articles/PMC27529/" },
  johnson2018: { label: "Johnson 2018", href: "https://www.tandfonline.com/doi/full/10.1080/03007995.2018.1475348" },
  yang2006: { label: "Yang 2006", href: "https://doi.org/10.1007/s12110-006-1005-z" },
  who: { label: "WHO", href: "https://www.fphandbook.org/sites/default/files/JHU%20HBk22%20-%20Chapter%2018.pdf" },
  gdCdc: { label: "광둥성 질병예방통제센터", href: "https://cdcp.gd.gov.cn/zzzq/jkts/content/post_4779475.html" },
} satisfies Record<string, GuideSource>;

/** 一句话。 */
function say(text: string, ...sources: GuideSource[]): GuideSentence {
  return { text, sources };
}

/** 只有一句的一段。 */
function line(text: string, ...sources: GuideSource[]): GuidePart {
  return { sentences: [say(text, ...sources)] };
}

/** 带小标题的一段。 */
function headed(heading: string, ...sentences: GuideSentence[]): GuidePart {
  return { heading, sentences };
}

/** 「长短不一」那句链到的块。 */
export const IRREGULAR_BLOCK_ID = "puberty";

/**
 * 讲解七块，依次排在周期页最下面。措辞守 .scratch/cycle-page spec「措辞要严谨」：「第 N 天」只从经期第一天数；
 * 各来源说法不同时写范围并注明；引原文的病名照原文（经前综合征、经前焦虑症、痛经、月经过多）。
 */
export const CYCLE_GUIDE: GuideBlock[] = [
  {
    id: "how",
    title: "예정일을 계산하는 방법",
    lead: "기록한 날짜로 다음 생리가 언제쯤 시작될지 예상해요. 날짜만으로 몸에서 실제로 어떤 변화가 일어났는지는 알 수 없어요.",
    hasDiagram: true,
    parts: [
      line("한 주기는 생리 첫날부터 다음 생리 시작 전날까지예요.", SOURCES.nhsFertility, SOURCES.msdCycle),
      line(
        "기록이 한 번뿐이면 주기는 28일, 생리 기간은 5일로 어림잡아요. 28일은 여러 사람을 조사한 주기 길이의 중앙값에 가깝고, 5일은 흔한 생리 기간이에요.",
        SOURCES.laplacePredictions,
        SOURCES.nhsPeriods,
      ),
      line(
        "두 번 이상 기록하면 최근 주기 중 최대 8개의 길이를 순서대로 놓고 중앙값을 구해요. 유난히 길거나 짧은 주기 하나가 결과에 미치는 영향을 줄일 수 있어요.",
        SOURCES.laplacePredictions,
      ),
      line(
        "먼저 15일 미만이거나 60일을 넘는 간격을 제외해요. 남은 간격 중 가장 짧은 것을 기준으로 그 1.6배 이상인 간격은 중간에 한 번 기록을 빠뜨렸을 가능성이 있어 제외해요. 기록이 오래 비었다고 해서 그동안 생리가 없었다고 볼 수는 없어요.",
        SOURCES.laplacePredictions,
      ),
      line("생리 기간은 최근 기록 최대 6회의 중앙값을 써요.", SOURCES.laplacePredictions),
      line(
        "마지막으로 기록한 시작일에 예상 주기 길이를 더하면 다음 예정일이에요. 같은 간격으로 앞으로 세 번의 예정일을 표시해요.",
        SOURCES.laplacePredictions,
      ),
      line(
        "이 화면에서는 각 예정일 전 5일을 ‘생리 전’으로 표시해요. MSD 매뉴얼에서 생리 전 불편감이 보통 생리 시작 5일 전부터 몇 시간 전 사이에 나타난다고 설명한 데 따른 설정이에요.",
        SOURCES.msdPms,
      ),
      line(
        "기록이 한 번뿐이거나 가장 긴 주기와 짧은 주기의 차이가 7일을 넘으면 예상 날짜를 연하게 표시해요. 중국 진료 지침도 규칙성을 판단할 때 7일을 기준으로 삼아요. 누락 가능성이 있는 간격을 제외했거나 예정일이 지났는데 새 기록이 없을 때도 연하게 표시해요.",
        SOURCES.laplacePredictions,
        SOURCES.chinaAub,
      ),
      line(
        "‘예정일과 실제 시작일의 평균 차이’는 지난 기록으로 예상이 얼마나 빗나갔는지 보여 줘요. 이미 끝난 각 주기에 대해 그전에 있던 기록만으로 예정일을 다시 계산하고, 실제 시작일과 며칠 차이 났는지 평균을 내요.",
        SOURCES.laplacePredictions,
      ),
      line(
        "그림은 28일 주기의 예시예요. 다음 생리 첫날인 29일째에서 14일을 거슬러 세면 배란일은 15일째예요. 이 예시에서 가임기는 배란 5일 전부터 1일 후까지인 10~16일째예요.",
        SOURCES.msdFertilityAwareness,
        SOURCES.msdCycle,
      ),
      line(
        "14일을 거슬러 세는 건 근삿값이에요. 실측 연구에서 배란부터 다음 생리까지의 기간(황체기)은 평균 약 12.4일이었고, 사람마다 약 2일의 차이가 있었어요. 28일 주기에서도 다음 생리 정확히 14일 전에 배란한 경우는 약 10%였어요. 그림의 배란일과 가임기는 원리를 설명하는 예시이며, 이 화면은 캐릭터별 배란일이나 가임기를 계산하지 않아요.",
        SOURCES.bull2019,
        SOURCES.fehring2006,
        SOURCES.wilcox2000,
      ),
      line("계산 방법은 LAPLACE Cycles가 공개한 자료를 참고했어요.", SOURCES.laplace),
    ],
  },
  {
    id: "basics",
    title: "생리 주기의 기초",
    lead: "한 주기 동안 몸에서 일어나는 변화와, 사람마다 또 주기마다 날짜가 달라지는 이유를 알아봐요.",
    parts: [
      {
        sentences: [
          say("난소의 변화를 기준으로 한 주기는 난포기, 배란, 황체기로 나뉘어요. 생리는 난포기의 첫 며칠에 해당해요.", SOURCES.msdCycle),
          say("생리혈은 자궁 내막이 떨어져 나와 몸 밖으로 배출되면서 생겨요.", SOURCES.msdCycle, SOURCES.cmaPuberty),
          say("생리가 끝나면 에스트로겐의 작용으로 자궁 내막이 다시 두꺼워져요.", SOURCES.msdEndocrinology),
          say(
            "배란 후에는 황체에서 분비되는 프로게스테론이 자궁 내막을 더 두껍게 해 배아가 착상할 준비를 해요. 수정되지 않으면 약 14일 뒤 황체가 퇴화하고 호르몬 수치가 떨어지면서 다음 생리가 시작돼요.",
            SOURCES.msdCycle,
          ),
        ],
      },
      {
        sentences: [
          say("주기 길이가 달라지는 주된 이유는 세 단계 중 난포기의 길이가 가장 많이 달라지기 때문이에요.", SOURCES.msdCycle),
          say(
            "황체기는 비교적 일정해요. MSD 매뉴얼은 평균 약 14일로 설명하고, 생리 앱 이용자의 실측 자료에서는 평균 약 12.4일이었어요.",
            SOURCES.msdEndocrinology,
            SOURCES.bull2019,
          ),
        ],
      },
      line("중국 진료 지침에서는 정상 주기를 21~35일(28±7일)로 보고, 최근 1년간 가장 길었던 주기와 가장 짧았던 주기의 차이가 7일 미만이면 규칙적인 것으로 봐요.", SOURCES.chinaAub),
      {
        sentences: [
          say(
            "생리 기간은 대개 2~7일이고 처음 이틀에 출혈이 가장 많아요. 중국 진료 지침은 7일 이내를, MSD 매뉴얼은 4~8일을 정상 범위로 제시해요.",
            SOURCES.nhsPeriods,
            SOURCES.chinaAub,
            SOURCES.msdCycle,
          ),
          say("한 번의 생리로 빠져나가는 혈액은 평균 약 30mL이며 정상 범위는 5~80mL예요.", SOURCES.msdEndocrinology),
        ],
      },
      line(
        "생리 앱 이용자 12만여 명의 60만여 주기를 분석했을 때 정확히 28일인 주기는 약 13%였어요. 같은 사람도 주기마다 며칠씩 차이가 날 수 있어요.",
        SOURCES.bull2019,
        SOURCES.fehring2006,
      ),
      line(
        "가임기가 여러 날인 이유는 난자가 배란 후 약 12시간 동안 수정될 수 있고 정자는 몸 안에서 3~5일 살아남을 수 있기 때문이에요. 배란 5일 전부터 1일 후까지 임신할 가능성이 있으며, 그림의 예시에서는 10~16일째에 해당해요.",
        SOURCES.msdCycle,
        SOURCES.wilcox2000,
      ),
    ],
  },
  {
    id: IRREGULAR_BLOCK_ID,
    title: "사춘기",
    lead: "초경 후 몇 년 동안은 주기가 고르지 않은 경우가 흔해요. 이 시기의 일반적인 범위와 진료가 필요한 경우를 알아봐요.",
    parts: [
      line("중국의 2019년 전국 조사에서 한족 여아의 초경 연령 중앙값은 12.0세였어요. 12세 여아 중 약 절반은 초경을 경험했다는 뜻이에요.", SOURCES.ma2023),
      line(
        "주기가 고르지 않은 건 배란이 아직 불규칙하기 때문인 경우가 많아요. 배란을 조절하는 시상하부·뇌하수체·난소 축이 충분히 성숙하지 않아 배란 시기가 달라져요.",
        SOURCES.cmaPuberty,
        SOURCES.shaw,
      ),
      line(
        "초경 후 첫해에는 주기가 불규칙한 경우가 흔해요. 초경 후 1~3년 동안에는 21~45일 주기도 정상 범위에 들어요.",
        SOURCES.adolescentAub,
        SOURCES.acog,
      ),
      line("보통 초경 후 2~3년에 걸쳐 주기가 조금씩 자리를 잡아요. MSD 매뉴얼은 대개 초경 5년 뒤에 규칙적으로 변한다고 설명해요.", SOURCES.cmaPuberty, SOURCES.msdPuberty),
      line(
        "만 15세가 되어도 초경이 없거나, 한 번이라도 생리 사이 간격이 90일을 넘으면 진료를 받으세요. 생리가 7일을 넘기거나 1~2시간마다 생리대를 갈아야 할 때도 진료가 필요해요.",
        SOURCES.acog,
        SOURCES.adolescentAub,
      ),
    ],
  },
  {
    id: "premenstrual",
    title: "생리 전과 생리 중",
    lead: "생리 전 며칠과 생리 중에 흔한 불편감, 원인과 지속 시간을 알아봐요.",
    parts: [
      line(
        "생리 전에는 짜증, 불안, 우울감, 불면, 집중력 저하, 심한 피로가 나타날 수 있어요. 배가 더부룩하거나 손발이 붓고 가슴이 붓거나 아프기도 해요.",
        SOURCES.msdPms,
        SOURCES.cmaPremenstrual,
      ),
      line(
        "증상이 시작되고 가라앉는 시기는 자료마다 조금 달라요. MSD 매뉴얼은 보통 생리 시작 5일 전부터 몇 시간 전 사이에 나타나 생리가 시작된 뒤 몇 시간 안에 가라앉는다고 설명해요. 중화의학회 자료에서는 생리 7~14일 전부터 나타날 수 있고 생리가 시작되면 서서히 완화된다고 해요.",
        SOURCES.msdPms,
        SOURCES.cmaPremenstrual,
      ),
      line("증상의 정도는 사람마다 다르고 같은 사람도 주기마다 달라요.", SOURCES.msdPms),
      line(
        "정확한 원인은 밝혀지지 않았어요. 호르몬 수치의 변화, 뇌의 세로토닌 변화, 유전적 요인 등이 관련될 수 있어요.",
        SOURCES.msdPms,
        SOURCES.cmaPremenstrual,
      ),
      line(
        "생리 중에는 아랫배가 아프고 통증이 허리나 다리까지 퍼질 수 있어요. 두통, 메스꺼움, 변비나 설사가 나타나기도 해요. 통증은 시작한 지 약 24시간 뒤에 가장 심하고 2~3일 뒤에 가라앉는 경우가 많아요.",
        SOURCES.msdCramps,
      ),
      line(
        "원발성 생리통은 대개 사춘기에 시작돼요. 전문가들은 생리 중에 분비되는 프로스타글란딘이 자궁 수축을 일으키면서 통증이 생기는 것으로 봐요.",
        SOURCES.msdCramps,
      ),
      line("여성의 30% 이상이 생리통으로 일상 활동에 영향을 받아요.", SOURCES.msdCramps),
      line(
        "갑자기 심한 통증이 생기거나 전에 없던 심한 통증, 지속되는 통증, 발열이 있으면 가능한 한 빨리, 보통 당일에 진료를 받으세요. 이런 증상이 없어도 평소보다 더 아프거나 오래 아프면 며칠 안에 진료를 받으세요.",
        SOURCES.msdCramps,
      ),
    ],
  },
  {
    id: "health",
    title: "흔한 건강 문제",
    lead: "생리와 관련된 질환 중 몇 가지를 소개해요. 모든 질환을 다룬 것은 아니며, 이 글만으로 진단할 수는 없어요. 나나 가까운 사람의 증상이 걱정된다면 생리 날짜와 증상을 기록해 산부인과에서 보여 주세요.",
    parts: [
      headed(
        "월경전증후군",
        say(
          "생리 시작 며칠 전부터 나타나는 신체적·심리적 증상으로, 대개 생리 첫날 몇 시간 안에 가라앉아요. 짜증, 불안, 우울감, 유방통과 두통이 흔해요.",
          SOURCES.msdPms,
        ),
        say(
          "의사는 증상을 바탕으로 진단하며 보통 매일 증상을 기록하도록 해요. 설탕, 소금, 카페인 섭취를 줄이고 운동하면 증상이 완화될 수 있고, 약물을 쓰기도 해요.",
          SOURCES.msdPms,
        ),
        say("미국 가임기 여성의 약 13~18%가 경험하며, 세계 각지의 추정치는 1~50%로 다양해요.", SOURCES.msdPms),
        say("일상생활이나 업무에 지장을 줄 만큼 증상이 심하다면 일찍 치료받는 것이 좋아요.", SOURCES.cmaPremenstrual),
      ),
      headed(
        "월경전불쾌장애",
        say(
          "월경전증후군 가운데 증상이 매우 심해 일, 사회생활이나 인간관계에 지장을 주는 경우예요. 일상 활동에 흥미를 잃거나 자살을 생각하기도 해요. 그런 생각이 들면 즉시 도움을 요청하세요.",
          SOURCES.msdPms,
        ),
        say(
          "진단에는 적어도 두 주기의 증상 기록이 필요해요. 선택적 세로토닌 재흡수 억제제(SSRI) 계열 항우울제를 흔히 쓰며, 인지행동치료도 도움이 될 수 있어요.",
          SOURCES.msdPms,
        ),
        say("미국 여성의 약 2~6%가 경험해요.", SOURCES.msdPms),
      ),
      headed(
        "생리통",
        say(
          "원인이 되는 다른 질환이 없으면 원발성 생리통이라고 해요. 대개 사춘기에 시작하고 이쪽이 더 흔해요. 다른 질환 때문에 생기는 속발성 생리통은 흔히 성인이 된 뒤 시작하며 가장 흔한 원인은 자궁내막증이에요.",
          SOURCES.msdCramps,
        ),
        say(
          "보통 임신 검사, 신체 진찰과 초음파 검사 등을 해요. 이부프로펜 같은 비스테로이드성 소염제나, 여기에 에스트로겐과 프로게스틴이 든 피임약을 더하는 치료로 통증을 완화할 수 있어요.",
          SOURCES.msdCramps,
        ),
        say("갑작스러운 심한 통증이나 지속되는 통증, 발열이 있으면 빠르게 진료를 받으세요.", SOURCES.msdCramps),
      ),
      headed(
        "과다월경",
        say(
          "평소보다 출혈이 오래가거나 출혈량이 많은 비정상 자궁 출혈의 한 형태예요. MSD 매뉴얼은 8일을 넘는 출혈 기간이나 약 90mL를 넘는 출혈량을 기준으로 제시하고, 중국 진료 지침은 7일을 넘는 생리 기간을 비정상으로 봐요.",
          SOURCES.msdAub,
          SOURCES.chinaAub,
        ),
        say("출혈이 멎지 않으면 철 결핍이나 빈혈이 생길 수 있어요. 원인에 따라 호르몬제 등 약물이나 수술로 치료해요.", SOURCES.msdAub),
        say(
          "1~2시간마다 생리대나 탐폰 하나가 흠뻑 젖거나, 핏덩이가 나오거나, 어지러우면 출혈량이 많을 수 있어요. 큰 핏덩이가 나오면 즉시 진료를 받으세요.",
          SOURCES.msdVaginalBleeding,
        ),
      ),
      headed(
        "다낭성 난소 증후군",
        say(
          "생리가 불규칙하거나 없고, 비만이 동반되거나 남성호르몬 증가로 체모가 많아지고 여드름이 생기기도 해요. 증상은 대개 사춘기에 나타나며, 난소에 낭종이 보인다는 사실만으로는 진단할 수 없어요.",
          SOURCES.msdPcos,
        ),
        say(
          "의사는 증상과 호르몬 혈액 검사, 초음파 검사 결과를 종합해 진단해요. 운동, 체중 감량, 에스트로겐과 프로게스틴을 포함한 약물이 증상 완화에 도움이 될 수 있어요.",
          SOURCES.msdPcos,
        ),
        say("여성의 약 5~10%에게서 나타나요.", SOURCES.msdPcos),
      ),
      headed(
        "자궁내막증",
        say(
          "자궁 안에 있어야 할 내막과 비슷한 조직이 자궁 밖에서 자라는 양성 질환이에요. 대표적인 증상은 생리통, 성교통과 난임이에요.",
          SOURCES.msdEndometriosis,
        ),
        say("확진을 위해 복강경 검사를 하는 경우가 많아요. 약물로 통증을 줄이고 자궁 밖 조직이 자라는 속도를 늦출 수 있어요.", SOURCES.msdEndometriosis),
        say(
          "전체 여성 중 얼마나 많은 사람이 겪는지는 정확히 알려지지 않았어요. 난임이 있는 여성에서는 약 30%, 만성 골반통이 있는 여성에서는 약 40%로 비율이 높아요.",
          SOURCES.msdEndometriosis,
        ),
      ),
      headed(
        "자궁근종",
        say(
          "여성 생식기에서 가장 흔한 양성 종양이에요. 증상이 없을 수도 있고, 비정상 출혈이나 골반 압박감, 통증을 일으키기도 해요.",
          SOURCES.msdFibroids,
        ),
        say("골반 진찰과 초음파 검사로 진단할 수 있어요. 불편한 증상이 있을 때 치료해요.", SOURCES.msdFibroids),
        say(
          "미국에서는 백인 여성의 약 70%, 흑인 여성의 약 80%가 50세가 되기 전에 자궁근종을 경험해요. 이 가운데 약 15~30%는 증상이 심해요.",
          SOURCES.msdFibroids,
        ),
      ),
      headed(
        "난소 낭종 파열과 난소 염전",
        say("난소 낭종은 대부분 양성이며 저절로 사라질 수 있어요. 황체 낭종이 터져 액체가 복강으로 흘러나오면 심한 복통이 생길 수 있어요.", SOURCES.msdOvarianCysts),
        say(
          "난소가 꼬이면 혈액 공급이 막혀 갑자기 골반에 심한 통증이 생겨요. 메스꺼움과 구토가 흔하고 열이 나기도 해요. 즉시 수술이 필요해요.",
          SOURCES.msdTorsion,
        ),
        say("전에는 없던 심한 아랫배 통증이 갑자기 생기거나 통증이 점점 심해지면 즉시 진료를 받으세요.", SOURCES.msdPelvicPain),
      ),
    ],
  },
  {
    id: "care",
    title: "곁에서 도와주는 방법",
    lead: "상대가 몸이 불편할 때 어떻게 배려할 수 있을까요?",
    parts: [
      line("충분히 자고 쉴 수 있도록 해 주세요. 아랫배를 따뜻하게 하거나 마사지하는 것, 규칙적인 운동이 생리통을 줄이는 데 도움이 될 수 있어요.", SOURCES.msdCramps),
      line("생리 전에는 설탕, 소금과 카페인을 줄이고 규칙적으로 운동하면 불편감을 완화하는 데 도움이 돼요. 초콜릿에도 카페인이 들어 있어요.", SOURCES.msdPms),
      line("통증이 심하면 이부프로펜 같은 진통제가 도움이 될 수 있어요. 효과가 없으면 의사와 다른 치료 방법을 상의할 수 있어요.", SOURCES.msdCramps),
      line("상대가 먼저 이야기하지 않으면 캐묻지 말고, 상대의 생리 주기를 두고 이러쿵저러쿵 말하지 마세요.", SOURCES.laplaceOvu),
    ],
  },
  {
    id: "myths",
    title: "흔한 오해",
    lead: "생리 주기에 관해 자주 듣는 이야기들을 연구 결과와 함께 살펴봐요.",
    parts: [
      headed(
        "❌ 함께 살면 생리 주기가 같아진다",
        say(
          "1년 넘게 추적한 연구에서는 생리 주기가 일치한다는 증거가 없었어요. 처음으로 주기 일치를 보고한 연구도 다시 분석해 보니 우연으로 설명할 수 있었어요. 주기 길이가 달라지면서 두 사람의 생리 날짜가 가까워졌다가 멀어지는 현상이 주기가 맞아가는 것처럼 보일 수 있어요.",
          SOURCES.yang2006,
        ),
      ),
      headed(
        "❌ 주기는 늘 28일이고 14일째 배란한다",
        say(
          "정확히 28일인 주기는 약 13%예요. 28일 주기에서도 배란이 가장 흔한 날은 16일째 무렵이에요.",
          SOURCES.bull2019,
          SOURCES.johnson2018,
        ),
      ),
      headed(
        "❌ 생리가 늦으면 임신이다",
        say(
          "과도한 다이어트, 급격한 체중 감소, 심한 스트레스, 장기간의 격렬한 운동으로도 생리 주기가 흐트러지거나 생리가 멎을 수 있어요.",
          SOURCES.cmaPuberty,
          SOURCES.msdAbsent,
        ),
        say("다만 가임기에 생리가 멎는 가장 흔한 원인은 임신이에요. 이 화면의 예상 날짜로는 임신 여부를 알 수 없어요.", SOURCES.msdAbsent),
      ),
      headed(
        "❌ ‘안전한 날’에는 임신할 가능성이 없다",
        say(
          "스트레스나 생활 리듬의 변화로 배란이 빨라지거나 늦어질 수 있어요. 달력만 보고 피임하는 방법을 일상적으로 사용할 경우, 1년 동안 100명 중 약 12명이 임신해요.",
          SOURCES.who,
          SOURCES.gdCdc,
        ),
      ),
      headed(
        "❌ 주기 기록은 임신 준비나 피임을 위해서만 한다",
        say("의사는 생리 주기를 체온이나 혈압처럼 건강 상태를 보여 주는 지표로 봐요. 기록을 남겨 두면 평소와 다른 변화를 일찍 알아차릴 수 있어요.", SOURCES.acog),
      ),
    ],
  },
];

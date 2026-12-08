// 教程的台词（规格「酒吧的店面」的「教程」，GLOSSARY.md「教程」）：はづき 下班顺路来带第一天当酒保的制作人，
// 点两杯教调酒。台词写死在这里，不调模型；流程（什么时候打开调酒台、上酒后接哪段）也写在每段的 `then` 上，
// 由 `lib/barTutorial` 照着走。
//
// - 她的一句是日语加中文字幕（ADR-0001），制作人的一句只有中文；每句带一个情绪，驱动她的立绘。
// - 打开调酒台的两段（两课）带一句备忘：这一杯的要点，制作人第一人称的心里话，调酒时写在文本框里（票 14）。
// - 饮品名：她的日语用目录的日文名，中文字幕用英文原名（同 `characters/bar_lines.toml`）；材料名两边都用瓶上的英文名。
// - 不讲讨厌的口味、「上得最好」、醉的门槛、电视、键盘快捷键、「离开」（规格的 Out of Scope）。

import type { Emotion } from "@/lib/standAnimations";

export type TutorialLine =
  | { who: "her"; ja: string; zh: string; emotion: Emotion }
  | { who: "producer"; zh: string; emotion: Emotion };

export type TutorialSectionId =
  | "opening"
  | "lesson1"
  | "first.sugar-rush"
  | "first.piano-man"
  | "first.other"
  | "lesson2"
  | "second.moonblast"
  | "second.other"
  | "closing"
  | "jukebox";

/** 一段打完以后接什么。 */
export type TutorialThen =
  /** 接着打这一段。 */
  | { type: "section"; section: TutorialSectionId }
  /** 打开调酒台，文本框写 `memo`（这一杯的要点）；上酒时按上的饮品 id 接一段反应，不在里面的（调成别的）接 `other`。
   * 调坏的上不了，不判。 */
  | { type: "mixer"; memo: string; reactions: { [drinkId: string]: TutorialSectionId; other: TutorialSectionId } }
  /** 教程的台词完了：弹出选曲界面（取不到音频时没有点唱机那段，收尾完了就回店门口）。 */
  | { type: "done" };

export type TutorialSection = {
  lines: readonly TutorialLine[];
  then: TutorialThen;
};

const her = (emotion: Emotion, ja: string, zh: string): TutorialLine => ({ who: "her", ja, zh, emotion });
const producer = (emotion: Emotion, zh: string): TutorialLine => ({ who: "producer", zh, emotion });

/** 教程从这一段开始。 */
export const TUTORIAL_START: TutorialSectionId = "opening";

export const TUTORIAL: Record<TutorialSectionId, TutorialSection> = {
  opening: {
    lines: [
      her("happy", "こんばんは～、プロデューサーさん。お店、開いてますか～？", "안녕하세요, 프로듀서님~ 아직 영업 중인가요?"),
      producer("surprised", "어서 오세요…… 어? 여긴 어쩐 일이에요?"),
      her("happy", "ふふ、事務所の帰りに、ちょっと寄り道です～", "후후, 사무소에서 돌아가는 길에 잠깐 들렀어요~"),
      her("calm", "今日からここでバーテンダーさん、なんですよね？", "오늘부터 여기서 바텐더로 일하신다면서요?"),
      producer("calm", "네, 오늘이 첫날이에요. 사실 아직 칵테일은 서툴러서요."),
      her("shy", "実は私、前にバーでアルバイトしてたことがあるんです", "실은 저도 예전에 바에서 아르바이트를 했거든요."),
      her("happy", "今日は私がお客さん役で、少しお手伝いしますね♪", "오늘은 제가 손님이 돼서 좀 도와드릴게요♪"),
      producer("happy", "그럼 부탁할게요."),
    ],
    then: { type: "section", section: "lesson1" },
  },

  lesson1: {
    lines: [
      her("calm", "じゃあ最初は、シュガーラッシュをお願いします～", "우선 Sugar Rush 한 잔 부탁드려요~"),
      her("thinking", "作り方は、左上に出るレシピブックに載ってますよ", "만드는 법은 왼쪽 위에 나오는 레시피 북에 있어요."),
      her("calm", "上のタブで、名前や味、種類から探せます～", "위쪽 탭에서 이름이나 맛, 종류별로 찾아볼 수 있어요~"),
      her("calm", "材料の瓶をシェイカーまで引っぱると、一つ分入ります", "재료 병을 셰이커로 끌어다 놓으면 한 번 분량이 들어가요."),
      her("calm", "入れ終わったら『ミックス』、もう一回押すと止まります", "재료를 다 넣으면 ‘섞기’를 누르세요. 한 번 더 누르면 멈춰요."),
      her("happy", "できあがったら、同じボタンをもう一回押せばお出しできます～", "완성되면 같은 버튼을 한 번 더 눌러 손님에게 건네세요~"),
      her("thinking", "失敗しちゃったら『リセット』で、最初からやり直せます", "잘못 만들었을 땐 ‘다시 만들기’를 눌러 다시 만들면 돼요."),
      her("calm", "混ぜている途中でも押せますからね～", "섞는 도중에도 누를 수 있어요~"),
      her("happy", "ふふ、もしピアノ マンが作れちゃったら、続きの説明は省きますね～", "후후, Piano Man까지 만드실 수 있다면 나머지 설명은 건너뛸게요~"),
      producer("calm", "좋아요, 해 볼게요."),
    ],
    then: {
      type: "mixer",
      memo: "주문은 Sugar Rush. 레시피 북을 확인하고, 잘못 만들면 처음부터 다시 하자.",
      reactions: { "sugar-rush": "first.sugar-rush", "piano-man": "first.piano-man", other: "first.other" },
    },
  },

  "first.sugar-rush": {
    lines: [
      her("happy", "……ん、甘くておいしいです～。ちゃんとシュガーラッシュですね", "……음, 달콤하고 맛있네요~ 제대로 만든 Sugar Rush예요."),
      her("happy", "初めてにしては上出来ですよ、プロデューサーさん", "첫 잔인데 솜씨가 좋으시네요, 프로듀서님."),
      her("calm", "じゃあ、もう一杯いきましょうか～", "그럼 한 잔 더 만들어 볼까요~"),
    ],
    then: { type: "section", section: "lesson2" },
  },

  "first.piano-man": {
    lines: [
      her("surprised", "あら～……これ、ピアノ マンじゃないですか", "어머…… 이거 Piano Man이잖아요?"),
      her("happy", "ふふ、私が教えることなんて、あんまりなさそうですね～", "후후, 제가 가르쳐 드릴 게 별로 없겠는데요~"),
      her("calm", "約束ですから、作り方の説明はここまでにしますね", "약속대로 만드는 법은 여기까지만 설명할게요."),
    ],
    then: { type: "section", section: "closing" },
  },

  "first.other": {
    lines: [
      her("thinking", "ん～……これ、シュガーラッシュではないですね～", "으음…… 이건 Sugar Rush가 아닌 것 같아요~"),
      her("calm", "でも、出していただいたものは、ありがたくいただきますね", "그래도 만들어 주셨으니 감사히 마실게요."),
      her("happy", "次の一杯で、取り返しましょうか～", "다음 잔으로 만회해 볼까요~"),
    ],
    then: { type: "section", section: "lesson2" },
  },

  lesson2: {
    lines: [
      her("calm", "次は、ムーンブラストをお願いします～", "이번엔 Moonblast 한 잔 부탁드려요~"),
      her("thinking", "これは『ブレンド』して作るお酒なんです", "이 칵테일은 오래 섞어서 만드는 ‘블렌드’예요."),
      her("calm", "ミックスを押したら、5秒以上待ってから止めてください", "‘섞기’를 누르고 5초 이상 기다렸다가 멈춰 주세요."),
      her("calm", "シェイカーが速く揺れ出したら、ブレンドになった合図ですよ～", "셰이커가 빠르게 흔들리면 블렌드가 됐다는 뜻이에요~"),
      her("thinking", "それと、レシピに氷とあったら、横の『氷』のボタンを押してくださいね", "레시피에 얼음이 있으면 옆에 있는 얼음 버튼도 눌러 주세요."),
      her("calm", "ムーンブラストは、氷入りです～", "Moonblast에는 얼음이 들어가요~"),
      producer("calm", "얼음을 넣고 5초 이상 섞기. 기억할게요."),
    ],
    then: {
      type: "mixer",
      memo: "이번엔 Moonblast. 얼음을 넣고 5초 이상 섞은 뒤 멈추자.",
      reactions: { moonblast: "second.moonblast", other: "second.other" },
    },
  },

  "second.moonblast": {
    lines: [
      her("happy", "……ふふ、冷たくて甘いです～。ちゃんとムーンブラストですね", "……후후, 시원하고 달콤해요~ 제대로 된 Moonblast네요."),
      her("happy", "これなら、安心してお店をお任せできますね", "이제 안심하고 가게를 맡길 수 있겠어요."),
    ],
    then: { type: "section", section: "closing" },
  },

  "second.other": {
    lines: [
      her("thinking", "ん～……ムーンブラスト、ではないですね～", "으음…… Moonblast는 아닌 것 같네요~"),
      her("happy", "大丈夫です。ブレンドは慣れですから～", "괜찮아요. 블렌드는 하다 보면 익숙해져요~"),
    ],
    then: { type: "section", section: "closing" },
  },

  closing: {
    lines: [
      her("calm", "あとは、いくつか覚えておいてほしいことを～", "마지막으로 몇 가지만 더 기억해 주세요~"),
      her("calm", "『大きいので』と頼まれたら、材料を全部倍にしてください", "큰 잔으로 주문하면 재료를 모두 두 배로 넣어 주세요."),
      her("thinking", "もともと量の多いレシピは、それだけで大きいサイズです", "원래 재료가 많이 들어가는 레시피는 그 자체가 큰 잔이에요."),
      her("calm", "氷の隣の『熟成』は、レシピに熟成とあるときに押します", "얼음 옆의 ‘숙성’은 레시피에 숙성이라고 적혀 있을 때 눌러요."),
      her("calm", "Karmotrineはお酒の成分で、入れても味は変わりません", "Karmotrine은 알코올 성분이라 넣어도 맛은 그대로예요."),
      her("calm", "レシピに『お好みで』とあれば、入れても入れなくてもいいんです", "레시피에 ‘취향대로’라고 적혀 있으면 양은 자유예요. 빼도 돼요."),
      her("thinking", "大きいサイズにするときも、そこは倍にしなくて大丈夫ですよ～", "큰 잔을 만들 때도 그 재료까지 두 배로 넣을 필요는 없어요~"),
      her("happy", "でも入れすぎると、お客さんが酔いやすくなっちゃいますから～", "그래도 너무 많이 넣으면 손님이 금방 취하니까요~"),
      her("calm", "それから、お客さんはいつも名前で頼むとは限りません", "손님이 늘 칵테일 이름으로 주문하는 건 아니에요."),
      her("calm", "『甘いの』とか『おしゃれなの』とか、味や種類だったり", "‘달콤한 걸로’, ‘멋진 걸로’ 하면서 맛이나 종류로 고르기도 하고,"),
      her("thinking", "いくつか条件をつけたり、何かにたとえたり……", "조건을 몇 가지 붙이거나 무언가에 빗대기도 해요……"),
      her("happy", "『おまかせで』なんて言われることもありますよ～", "‘알아서 주세요’ 하는 손님도 있고요~"),
      her("calm", "作っている間は、注文が下に出ますから、忘れても大丈夫です", "만드는 동안 주문 내용이 아래에 뜨니 잊어버려도 괜찮아요."),
      her("thinking", "違うものを出すと、ちょっと文句を言われちゃうかもですけど", "다른 걸 내면 손님이 한마디 할지도 모르지만요."),
      her("happy", "作り直しはなしですから、気楽にいきましょう～", "다시 만들 필요는 없으니까 편하게 하세요~"),
      producer("happy", "알겠어요. 정말 큰 도움이 됐어요."),
      her("happy", "ふふ、どういたしまして。初日、がんばってくださいね～", "후후, 별말씀을요. 첫날 힘내세요~"),
    ],
    then: { type: "section", section: "jukebox" },
  },

  jukebox: {
    lines: [
      her("surprised", "あ、そうそう、もうひとつだけ～", "아, 맞다. 딱 한 가지만 더요~"),
      her("calm", "このジュークボックス、先に12曲選ばないと鳴らないんです", "이 주크박스는 먼저 12곡을 골라야 음악이 나와요."),
      her("happy", "お店を開ける前に、選んでおいてくださいね～", "가게 문을 열기 전에 골라 두세요~"),
    ],
    then: { type: "done" },
  },
};

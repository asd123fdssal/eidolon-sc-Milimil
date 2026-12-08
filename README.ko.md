<div align="center">

<img src="docs/images/landing.webp" alt="283 프로덕션의 아이돌과 대화하는 Eidolon-SC" width="100%">

***아이돌마스터 샤이니 컬러즈*의 아이돌과 실시간으로 대화하는 AI 프로젝트**

음성 통화 · 문자 대화 · 원작 에피소드 회상 · 아이돌 간 기억 공유

[简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md) · **한국어**

[![CI](https://img.shields.io/github/actions/workflow/status/Sallyn0225/eidolon-sc/ci.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=CI)](https://github.com/Sallyn0225/eidolon-sc/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)](backend/pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Pipecat](https://img.shields.io/badge/Pipecat-WebRTC-6E56CF?style=flat-square)](https://github.com/pipecat-ai/pipecat)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=nextdotjs&logoColor=white)](frontend/package.json)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)](frontend/package.json)
[![Docker Compose](https://img.shields.io/badge/Docker_Compose-2496ED?style=flat-square&logo=docker&logoColor=white)](docker-compose.yml)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/License-AGPL--3.0--or--later-A42E2B?style=flat-square&logo=gnu&logoColor=white)](LICENSE)

[미리보기](#-미리보기) · [기능](#-기능) · [빠른 시작](#-빠른-시작) · [설정 안내](docs/configuration.en.md) · [배포 안내](docs/deploy.md) · [아키텍처 결정 기록](docs/adr/)

</div>

---

> [!WARNING]
> **이 포크는 성인 전용(18+)입니다.** 호감도 85 이상인 친밀 단계에서 성인용 대화, 사진, 통화 음성이 활성화되며, 직접 설정한 NovelAI 호환 서비스가 노골적인 이미지를 생성할 수 있습니다. 미성년자가 접근할 수 있는 곳에 배포하거나 미성년자에게 제공하지 마세요.
>
> 성인 콘텐츠는 친밀 단계에서만 제공되며 재사용 대기 중에는 비활성화됩니다. 이를 원하지 않으면 호감도를 85 미만으로 유지하세요. 대상은 성인 캐릭터로 한정되지만 `affinity.nsfw_open`은 호감도 단계와 대기 상태만 확인합니다. 운영자는 대상 캐릭터의 나이를 직접 확인하고 필요한 경우 `affinity.NSFW_TIER` 또는 캐릭터 설정을 조정해야 합니다.

Eidolon-SC에서는 **283 프로덕션의 프로듀서**가 되어 아이돌과 문자를 주고받거나 통화할 수 있습니다. 아이돌은 저마다의 말투로 일본어로 답하고, 대사마다 중국어 자막이 붙습니다. 자신이 등장한 게임 속 에피소드뿐 아니라 프로듀서에게 들은 이야기도 기억하고 다른 아이돌에게 전합니다.

8개 유닛의 **아이돌 28명**과 사무원 나나쿠사 하즈키가 준비되어 있습니다. 공개 배포 시 Google 또는 GitHub 계정으로 로그인할 수 있습니다.

> [!NOTE]
> 이 저장소는 [Eidolon-SC](https://github.com/Sallyn0225/eidolon-sc)의 포크로, 피드와 편지 등 원본의 `v0.5.1` 기능까지 반영했습니다.
>
> - **친밀 단계**에서는 대화와 음성, 사진의 내용이 달라집니다. 모델이 사진 태그를 작성해 NovelAI 호환 API로 보내며, 호감도가 최대라면 촬영 내용을 지정하는 요청에도 응할 수 있습니다.
> - **그룹 채팅**에서는 참여자마다 주제와의 관련성에 따라 서로 다른 타이밍에 답합니다. 프로듀서도 한 명의 참여자입니다. 여러 그룹을 만들고 초대, 이름 변경, 해산, 멤버 목록 확인이 가능하며 읽지 않은 메시지는 빨간 점으로 표시됩니다.
> - **술집**에는 손님 음성, 효과음, 배경 음악이 있으며 대사 표시 속도를 조절할 수 있습니다. 매번 방문할 때마다 음료의 완성도에 따라 호감도가 오릅니다. 상승량은 원본의 두 배이며 시간당 방문 횟수 제한은 없습니다.
> - **일정**은 이번 주부터 3주간 편성할 수 있고 언제든 취소하거나 다시 배치할 수 있습니다. **호감도** 변화는 네 단계로 표시되며 가장 좋아하는 선물은 4단계까지 오릅니다.
> - **자막과 그룹 채팅**에는 공식 중국어 간체 이름을 사용합니다(예: ルカ → 路加, めぐる → 巡). 새벽 1시부터 오전 7시까지는 아이돌이 개인 대화나 그룹 채팅에서 먼저 말을 꺼내지 않습니다.
>
> 원본 프로젝트는 PR을 받지 않습니다. 이 포크의 변경 소스는 AGPL-3.0-or-later로 공개되며, 원작 스토리 데이터·음색·일러스트는 배포하지 않습니다. Spine Runtimes에는 별도 라이선스가 적용됩니다. [ADR-0003](docs/adr/0003-corpus-and-voices-stay-private.md) · [ADR-0009](docs/adr/0009-spine-runtime-without-editor-license.md)

> [!IMPORTANT]
> 이 프로젝트는 반다이 남코 및 《아이돌마스터》 시리즈 권리자와 무관한 비공식 팬 프로젝트이며, 캐릭터는 AI가 연기합니다. 스토리 데이터는 직접 준비해야 합니다. 로그인한 사용자는 캐릭터의 답변을 통해 원작 스토리를 간접적으로 접할 수 있습니다. [데이터 배포 방침](docs/adr/0003-corpus-and-voices-stay-private.md) · [공개 운영 시 고려 사항](docs/adr/0006-open-to-the-public-with-oauth.md)

## 📸 미리보기

<p align="center">
  <img src="docs/images/call-demo.webp" alt="마노가 일본어로 답하며 표정이 바뀌는 통화 화면" width="100%">
  <br>
  <sub>마노(櫻木真乃)에게 중국어로 말을 걸면 일본어 음성과 자막으로 답합니다. 대사에 담긴 감정에 맞춰 표정도 바뀝니다.</sub>
</p>

<table>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/app-dark.webp">
        <img src="docs/images/app-light.webp" alt="히오리에게 들은 고양이 이야기를 꺼내는 코가네">
      </picture>
      <p align="center"><sub><b>기억 공유</b> · 히오리에게만 고양이 이야기를 했는데, 코가네가 「灯織から聞いたばい」(히오리한테 들었어!)라며 말을 꺼냅니다.</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/outfits.webp" alt="의상 선택 화면">
      <p align="center"><sub><b>의상</b> · 게임의 모든 카드 의상을 입혀 보고 사복과 무대 의상을 바꿀 수 있습니다.</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/photo.webp" alt="메구루가 사진을 보내는 대화 화면">
      <p align="center"><sub><b>사진</b> · 부탁하면 지금 모습이 담긴 사진을 찍어 보냅니다.</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/gifts.webp" alt="선물, 업적, 달력이 있는 놀이 화면">
      <p align="center"><sub><b>놀이</b> · 뽑기, 선물, 업적, 달력을 한곳에서 확인합니다.</sub></p>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <img src="docs/images/schedule.webp" alt="왼쪽의 업무 목록과 오른쪽의 주간 일정표">
      <p align="center"><sub><b>일정</b> · 매주 월요일에 나오는 업무를 일정표에 배치하고 저장하면 아이돌도 자신의 일정을 알게 됩니다.</sub></p>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <img src="docs/images/cycles.webp" alt="기록한 생리 기간과 다음 예상일을 보여 주는 달력">
      <p align="center"><sub><b>생리 주기</b> · 컨디션을 보고 생리 기간을 기록하면 다음 예상일과 계산 근거를 확인할 수 있습니다.</sub></p>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <img src="docs/images/bar.webp" alt="픽셀 아트로 그린 VA-283의 손님, 조주대와 주크박스">
      <p align="center"><sub><b>VA-283</b> · 술집을 찾은 아이돌의 주문에 맞춰 음료를 만듭니다. <i>VA-11 HALL-A</i>에 경의를 담은 디자인입니다.</sub></p>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="33%"><img src="docs/images/phone-list.webp" alt="모바일 대화 목록"></td>
    <td width="33%"><img src="docs/images/phone-chat.webp" alt="모바일 대화 화면"></td>
    <td width="33%"><img src="docs/images/phone-call.webp" alt="모바일 통화 화면"></td>
  </tr>
  <tr>
    <td align="center"><sub>최근 연락순으로 정렬되며 중국어 이름, 가나, 로마자, 유닛명으로 검색할 수 있습니다.</sub></td>
    <td align="center"><sub>일본어 대사마다 중국어 자막이 표시됩니다.</sub></td>
    <td align="center"><sub>휴대폰에서는 통화 화면이 전체 화면으로 열립니다.</sub></td>
  </tr>
</table>

<details>
<summary><b>첫 화면</b> · 한 줄기 흰빛이 캐릭터 29명을 상징하는 색으로 나뉩니다.</summary>

<br>

<img src="docs/images/landing-tour.webp" alt="스크롤에 따라 바뀌는 첫 화면" width="100%">

</details>

## ✨ 기능

**아이돌과의 일상**

- 🎙️ **실시간 음성 통화** · 중국어나 일본어로 WebRTC 양방향 통화를 할 수 있습니다. 상대가 말하는 중에도 끼어들 수 있습니다.
- 🇯🇵 **일본어 음성과 중국어 자막** · 캐릭터 고유의 말버릇을 살려 일본어로 답하고 대사마다 중국어 자막을 표시합니다. 고유 명사는 발음표에 따라 읽습니다. [ADR-0001](docs/adr/0001-japanese-replies-with-chinese-subtitles.md)
- 🎭 **움직이는 일러스트** · 통화 중 원작의 Spine 캐릭터가 숨을 쉬고 눈을 깜박이며 대사에 맞춰 입과 표정을 움직입니다. 새 카드 의상도 매주 동기화됩니다.
- 📷 **사진** · 부탁하면 자신의 모습과 현재 상황에 맞는 사진을 찍어 보냅니다. 이 포크의 친밀 단계에서는 위의 성인 콘텐츠 안내가 적용됩니다. [설정 안내](docs/configuration.en.md#photos)
- 💗 **호감도와 선물** · 말에 따라 가까워지거나 멀어지며, 거듭 불쾌하게 하면 통화나 대화를 끝냅니다. 「玩法」(놀이)에서 매일 뽑은 선물을 건네면 반응을 볼 수 있고, 업적을 달성하면 추가 뽑기 기회를 얻습니다.
- 📅 **달력** · 아이돌과 프로듀서의 생일, 일본 공휴일을 표시하며 아이돌도 당일에 이를 알아봅니다.
- 🗓️ **일정** · 매주 공개되는 업무를 배치하면 아이돌이 그 일정을 대화에 반영합니다. 업무를 마치면 호감도가 오릅니다. [설정 안내](docs/configuration.en.md#schedules)
- 🌙 **생리 주기** · 생리 전이나 생리 중에는 컨디션이 달라져 배려하는 말에 반응합니다. 언행을 보고 기간을 기록하면 다음 예상일과 계산 방법을 확인할 수 있습니다. [설정 안내](docs/configuration.en.md#cycles)
- 🍸 **VA-283** · 손님의 주문에 맞춰 음료를 만듭니다. 첫 방문에는 하즈키가 만드는 법을 알려 주고, 매일 첫 주문을 마치면 뽑기 기회가 생깁니다. 화면과 조주 방식은 《VA-11 HALL-A》에서 영감을 받았습니다.
- 💌 **먼저 오는 연락** · 한동안 대화하지 않으면 아이돌이 먼저 안부를 묻습니다. 가까운 사이일수록 더 빨리 연락합니다. [설정 안내](docs/configuration.en.md#reach-outs)
- ✉️ **편지** · 사이가 가까워진 날, 생일, 처음 만난 기념일에는 편지를 써서 자신의 목소리로 읽어 줍니다. [설정 안내](docs/configuration.en.md#letters)
- 🌅 **피드** · 대화한 아이돌이 사진, 실제 장소, 도쿄 날씨를 곁들인 근황을 올립니다. 다른 아이돌과 프로듀서가 좋아요나 댓글을 남길 수 있고 내 댓글에 답하기도 합니다. [설정 안내](docs/configuration.en.md#moments)
- 🌦️ **날씨** · 아이돌은 현재 도쿄 날씨를 알고 있습니다. 프로필에 내 도시를 지정하면 현지 날씨와 기상특보도 알아보고, 오랜만에 연락하거나 날씨가 평소와 다를 때 안부를 묻습니다. [설정 안내](docs/configuration.en.md#weather)

**아이돌이 기억하는 것**

- 📖 **원작 에피소드 회상** · 스토리 데이터를 가져오면 **자신이 등장한** 공식 에피소드를 기억해 냅니다.
- 🔄 **게임과 동기화** · 명령 하나로 팬 번역과 일본어 원문을 동기화해 새 카드와 이벤트도 일주일 안에 회상할 수 있습니다. 노래와 라이브 공연도 세계관에 반영됩니다.
- 🧠 **아이돌 간 기억 공유** · 히오리에게 한 이야기를 코가네가 “히오리한테 들었는데…”라며 꺼낼 수 있습니다. 저장된 기억은 직접 확인하고 삭제할 수 있습니다. [ADR-0002](docs/adr/0002-shared-memory-with-source-character.md)
- 🗂️ **대화 기록** · 언제든 새 대화를 시작하고 이전 대화를 다시 읽거나 삭제할 수 있습니다.
- 🪪 **프로듀서 프로필** · 호칭, 성별, 시간대, 생일을 설정할 수 있습니다. 생일에는 축하 인사를 받습니다.
- 📊 **통계** · 주고받은 대화 횟수, 통화 시간, 선물 수를 확인하고 공유용 이미지로 저장할 수 있습니다.
- ⚡ **필요할 때만 검색** · 대사마다 자료 조회가 필요한지 먼저 판단해 가벼운 인사에 검색 지연이 생기지 않습니다.

**배포와 운영**

- 👥 **공개 운영** · Google·GitHub 로그인 또는 초대 링크 가입을 지원합니다. 사용량과 기억은 사용자별로 관리하며, 사용자가 자신의 데이터를 완전히 삭제할 수 있습니다. 데이터베이스는 매일 암호화해 별도 장소에 백업합니다.
- 📦 **데이터 내보내기** · 대화, 사진, 기억, 프로듀서 프로필을 ZIP 파일로 옮겨 다른 서버에서 이어갈 수 있습니다. 호감도, 선물, 일정, 술집 방문 기록은 기존 서버에 남습니다. [ADR-0025](docs/adr/0025-data-packages-leave-affinity-and-gifts-behind.md)
- 🔑 **개인 API 키** · 사용자 자신의 대화 모델, 음성 합성·인식, 이미지 생성 키로 개인 크레딧을 쓸 수 있으며 조건에 따라 서버 사용 한도에서 제외됩니다. 키는 브라우저에만 저장됩니다. [설정 안내](docs/configuration.en.md#bring-your-own-keys) · [ADR-0017](docs/adr/0017-own-api-keys-stay-in-the-browser.md)
- 🛠️ **관리자 화면** · 사용량, 비용, 진행 중인 통화를 확인하고 재시작 없이 모델과 한도를 변경하거나 사용자를 차단하고 공지를 게시합니다. 개인 대화와 기억은 관리자에게 표시되지 않습니다.
- 🚦 **서비스 상태** · 사용자가 대화 목록에서 각 서비스의 작동 상태를 확인할 수 있습니다.
- 🔌 **서비스 교체** · OpenAI Chat Completions, Responses, Anthropic Messages를 지원합니다. 음성 인식과 임베딩은 각각 두 제공자, 판정 모델은 세 제공자 중에서 선택하며 서비스별 프록시 설정도 가능합니다.
- 🚀 **배포 자동화** · 운영용 Docker Compose 구성에 자동 HTTPS를 제공하는 Caddy와 TURN 중계용 coturn이 포함됩니다. CI가 이미지를 빌드해 GHCR에 게시합니다.

## 🚀 빠른 시작

### 코딩 에이전트로 배포하기

Claude Code, Codex, Cursor 등에 다음과 같이 요청하면 [배포 절차](docs/agents/deploying.md)에 따라 설치와 오류 해결을 안내받을 수 있습니다.

```text
https://github.com/asd123fdssal/eidolon-sc-Milimil.git 저장소를 복제하고 docs/agents/deploying.md에 따라 배포를 도와줘.
계정 등록이나 API 키 발급이 필요한 곳은 방법을 알려 줘. 키는 내가 직접 .env에 입력할게.
```

> [!NOTE]
> 스토리 원문과 캐릭터 일러스트는 저작권상 저장소에 포함되지 않습니다. 배포 후 안내서의 절차에 따라 동기화하세요. 동기화 전에는 캐릭터 설정만으로 답하고 통화 화면에는 배경만 표시됩니다.

### 직접 실행하기

Docker와 Docker Compose, 스트리밍 출력과 도구 호출을 지원하는 대화 모델이 필요합니다. Windows 등에서 Docker 없이 실행하려면 아래 개발 절차와 [배포 절차](docs/agents/deploying.md)의 실행 방식 안내를 참고하세요.

```sh
git clone https://github.com/asd123fdssal/eidolon-sc-Milimil.git && cd eidolon-sc-Milimil
cp .env.example .env    # CHAT_LLM_BASE_URL, CHAT_LLM_API_KEY, CHAT_LLM_MODEL을 입력하고 EIDOLON_DEV_LOGIN=1을 추가합니다.
docker compose up --build
```

<http://localhost:3000>을 열고 오른쪽 위 「登录」(로그인) → 「开发登录」(개발용 로그인)을 선택하세요. 원하는 이름을 입력하고 개인정보 처리방침, 이용약관, 연령 확인 절차를 마치면 대화 목록이 열립니다. 아이돌을 선택해 대화를 시작하세요. 이 포크의 이용 대상은 만 18세 이상입니다.

대화 모델만 설정하면 문자 채팅을 시작할 수 있습니다. 다른 기능을 사용하려면 아래 설정을 추가하세요.

| 기능 | 필요한 설정 |
|---|---|
| 문자 채팅 | `CHAT_LLM_*` |
| 음성 통화 | `FISH_AUDIO_API_KEY`와 음성 인식 키 `SONIOX_API_KEY`(기본값) 또는 Alibaba Cloud Model Studio의 `DASHSCOPE_API_KEY` |
| 스토리 데이터 | 임베딩 키 `SILICONFLOW_API_KEY`(기본값) 또는 `GEMINI_API_KEY` |
| 검색과 기억 | 임베딩 키, 재정렬용 `SILICONFLOW_API_KEY`, 판정 모델용 `JEV_API_KEY`(기본값) 또는 Cloudflare·Alibaba Cloud Model Studio 인증 정보 |
| 사진 | 판정 모델과 이미지 생성 키 `NOVELAI_API_KEY` |
| 캐릭터 일러스트, 인사 음성, 술집 음악 | `EIDOLON_STAND_ASSETS_URL`과 에셋을 저장한 버킷 |

서비스별 설정 방법은 [설정 안내(영어)](docs/configuration.en.md), 전체 환경 변수는 [`.env.example`](.env.example)을 참고하세요. 설정 후 `docker compose run --rm backend eidolon doctor`를 실행하면 연결, 키, 프록시 문제를 점검할 수 있습니다. 직접 실행하는 경우에는 `backend/`에서 `uv run --env-file=../.env eidolon doctor`를 사용하세요.

## 🧩 아키텍처

```mermaid
flowchart LR
    subgraph Browser["브라우저 · Next.js"]
        Landing["첫 화면"]
        UI["대화 목록 · 대화 · 통화 화면"]
        Admin["관리자 화면"]
    end

    subgraph Backend["백엔드 · FastAPI + Pipecat"]
        API["HTTP API"]
        Call["통화 처리"]
        Engine["대화 엔진"]
        Retrieval["검색"]
        Memory["기억"]
        DB[("SQLite<br/>대화 · 사진 · 기억 · 스토리 데이터")]
    end

    Bucket[("객체 스토리지<br/>일러스트 · 인사 음성 · 술집 음악")]

    UI -- "문자 대화 /api/*" --> API
    Admin --> API
    UI <-- "WebRTC 음성 + 자막" --> Call
    Landing & UI -. "일러스트, 인사 음성, 술집 음악" .-> Bucket
    API --> Engine
    Call -- "음성 인식<br/>Soniox 또는 Alibaba Cloud Model Studio" --> Engine
    Engine -- "Fish Audio 음성 합성<br/>(발음표 적용)" --> Call
    Engine --> Retrieval
    Engine --> Memory
    Retrieval --> DB
    Memory --> DB
    Engine <--> ChatLLM["대화 모델"]
    Retrieval <--> Judge["판정 모델<br/>Jev, Clef 또는 Alibaba Cloud Model Studio"]
    Retrieval <--> Emb["임베딩<br/>Qwen3-Embedding 또는 Gemini"]
    Retrieval <--> SF["SiliconFlow<br/>Qwen3-Reranker"]
    Memory <--> BgLLM["백그라운드 모델"]
    Engine <--> Image["이미지 생성<br/>NovelAI"]
```

- 문자와 음성은 **같은 대화 엔진**을 거쳐 하나의 대화 기록에 저장됩니다. 통화할 때는 엔진 앞뒤에 음성 인식과 합성 단계가 추가됩니다.
- 모델은 `<ja>…</ja><zh>…</zh>` 단위로 답변을 스트리밍합니다. 일본어 구간이 도착하는 즉시 음성 합성을 시작합니다.

## 📚 문서

| 문서 | 내용 |
|---|---|
| [설정 안내(영어)](docs/configuration.en.md) | 모델, 캐릭터, 통화, 일러스트, 스토리 데이터, 검색, 기억, 사진, 로그인, 개인 키, 프록시, 서비스 상태, 관리자 화면 |
| [배포 안내(중국어)](docs/deploy.md) | VPS 도메인과 방화벽, OAuth, 주간 스토리 동기화, 일러스트와 인사 음성, 업그레이드, 백업·복원, 문제 해결 |
| [`.env.example`](.env.example) | 전체 환경 변수와 설명 |
| [아키텍처 결정 기록](docs/adr/) | 일본어 음성, 기억 공유, 공개 운영, 개인 키를 브라우저에 저장하는 이유 |
| [`GLOSSARY.md`](GLOSSARY.md) | 프로젝트 용어집 |
| [커뮤니티 포크(중국어)](docs/community-forks.md) | 다른 포크에서 만든 기능과 자신의 포크를 등록하는 방법 |
| [`DESIGN.md`](DESIGN.md) · [`PRODUCT.md`](PRODUCT.md) | 디자인 시스템과 제품 방향 |

## 🌐 배포

운영 설정인 [`docker-compose.prod.yml`](docker-compose.prod.yml)은 HTTPS 진입점인 Caddy, 프런트엔드, 백엔드, TURN 중계 서버인 coturn을 실행합니다. CI에서 GHCR에 게시한 이미지를 다음 명령으로 실행합니다.

```sh
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
```

`deploy/db-backup.sh`는 데이터베이스를 매일 암호화해 비공개 버킷에 백업합니다. 기본 보관 기간은 30일입니다. 자세한 절차는 [배포 안내(중국어)](docs/deploy.md)를 참고하세요.

## 💻 개발

**백엔드** · Python 3.11 이상과 [uv](https://docs.astral.sh/uv/)를 사용합니다.

```sh
cd backend
uv sync
uv run pytest && uv run pyright && uv run ruff check
uv run --env-file=../.env eidolon serve   # 8000번 포트에서 실행하며 ../characters/characters.toml을 읽습니다.
```

**프런트엔드** · Next.js 16, [shadcn/ui](https://ui.shadcn.com/), Tailwind CSS v4를 사용합니다.

```sh
cd frontend
npm install
npm run typecheck && npm test && sh scripts/check-discipline.sh
npm run build && BACKEND_URL=http://localhost:8000 npm run start   # 3000번 포트에서 실행하며 /api/* 요청을 백엔드로 전달합니다.
```

- **화면 디자인** · LINE을 닮은 간결한 화면에 아이돌별 상징색을 사용합니다. 첫 화면은 항상 어두운 테마를 사용하는 독립적인 디자인입니다. [ADR-0016](docs/adr/0016-landing-page-is-its-own-visual-world.md) · [디자인 규격](DESIGN.md) · [컴포넌트 작성 규칙](frontend/AGENTS.md)
- **캐릭터 일러스트** · 프런트엔드에도 `.env`와 같은 `EIDOLON_STAND_ASSETS_URL`을 설정하세요.
- **README 이미지** · 프런트엔드와 백엔드를 실행한 뒤 `frontend/`에서 `npm run readme-media`를 실행하면 `docs/images/`의 스크린샷과 애니메이션을 다시 촬영합니다.
- **CI** · PR과 main 브랜치 푸시마다 GitHub Actions가 위 검사와 ShellCheck를 실행하고 두 이미지를 빌드합니다. main 또는 `v*` 태그에 푸시하면 GHCR에 게시합니다. Dependabot은 매주 월요일 의존성 업데이트를 제안합니다.

## 📁 프로젝트 구조

```text
eidolon-sc/
├── backend/          # FastAPI + Pipecat 백엔드, 대화 엔진, 통화, 검색, 기억, 동기화, CLI(eidolon)
│   ├── src/eidolon/
│   ├── eval/         # 재정렬·판정·기억 평가 세트(질문과 레이블만 포함)
│   └── tests/
├── frontend/         # Next.js 첫 화면, 대화, 통화, 설정, 관리자 화면
├── characters/       # 캐릭터 설정, 시트, 프로필 이미지, 발음표, 세계관
├── corpus/           # 스토리 데이터와 미러 캐시(Git에 포함되지 않음)
├── deploy/           # Caddyfile, 스토리·일러스트 동기화, 데이터베이스 백업
├── scripts/          # OAuth 앱 설정 도우미(setup-oauth.sh)
├── docs/             # 설정·배포 안내, 아키텍처 결정 기록, README 이미지
├── docker-compose.yml          # 로컬 개발
└── docker-compose.prod.yml     # 운영 배포
```

## 📄 라이선스

프로젝트 코드는 [GNU Affero General Public License v3.0](LICENSE)(AGPL-3.0) 또는 선택에 따라 그 이후 버전으로 배포됩니다. 코드를 수정해 네트워크 서비스로 제공하면 해당 사용자에게 수정된 소스 코드를 제공해야 합니다.

이 라이선스는 저장소의 코드와 문서에 적용됩니다. 다음 콘텐츠에는 별도 조건이 적용됩니다.

- **게임 콘텐츠** · 스토리 데이터, 캐릭터 음색, 일러스트는 저장소에 포함되지 않으며 각 출처의 이용 조건을 따라야 합니다(ADR-0003). 캐릭터 시트, 설정 자료, 프로필 이미지, README 스크린샷에 나오는 캐릭터와 설정의 권리는 원작 권리자에게 있습니다.
- **Spine Runtimes** · 통화 화면의 캐릭터를 표시하는 [Spine Runtimes](frontend/public/vendor/spine-3.6/README.md)는 수정 없이 포함되며 자체 라이선스가 적용됩니다. [`LICENSING.md`](LICENSING.md)는 AGPL 제7조에 따라 두 소프트웨어를 함께 배포할 수 있는 추가 권한을 부여합니다. [ADR-0009](docs/adr/0009-spine-runtime-without-editor-license.md)
- **VA-11 HALL-A 에셋** · 술집의 원본 이미지(`frontend/public/bar/img/`, 레시피 카드의 공식 중국어 문구 포함), 프레임의 VA-283 로고, 원곡 및 효과음의 저작권은 Sukeban Games에 있습니다. 음악과 효과음은 배포할 때 버킷에 업로드합니다. [라이선스 상세](LICENSING.md)
- **글꼴과 효과음** · 첫 화면의 서브셋 글꼴과 술집의 Fusion Pixel에는 SIL Open Font License가 적용됩니다. 글꼴 파일은 `frontend/src/app/(landing)/fonts/`와 `frontend/public/bar/fonts/`에 있습니다. 통화 효과음의 출처와 라이선스는 [크레디트](frontend/public/sounds/CREDITS.md)를 참고하세요.

## 🙏 감사의 말

- [LAPLACE Eidolon](https://laplace.live/eidolon) · VTuber 밍첸나이뤼(明前奶绿)를 위한 실시간 음성 AI 프로젝트로, 코드 재사용 없이 아키텍처를 참고했습니다.
- [LAPLACE Cycles](https://laplace.live/cycles) · 생리 주기 예측 방법을 공개해 주셔서 감사합니다. 코드를 재사용하지 않고 계산 방식을 참고했습니다.
- [SCTranslationData](https://github.com/ShinyGroup/SCTranslationData) · 스토리 원문과 중국어 번역
- [ShinyColorsDB](https://github.com/ShinyColorsDB) · 원작 스크립트 미러와 캐릭터 일러스트
- [Pipecat](https://github.com/pipecat-ai/pipecat) · 실시간 음성 처리와 WebRTC 전송
- [Fish Audio](https://fish.audio/) · 음성 합성
- [Soniox](https://soniox.com/), [Alibaba Cloud Model Studio](https://www.aliyun.com/product/bailian) · 음성 인식
- [SiliconFlow](https://siliconflow.cn/) · Qwen3 임베딩 및 재정렬 모델
- [Google Gemini API](https://ai.google.dev/) · 선택 가능한 Gemini 임베딩 서비스
- [TypeSafe Jev](https://docs.typesafe.ai/), [OpenRouter](https://openrouter.ai/), [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/), [Alibaba Cloud Model Studio](https://www.alibabacloud.com/help/en/model-studio/) · 판정 모델
- [Spine Runtimes](https://github.com/EsotericSoftware/spine-runtimes) · 캐릭터 애니메이션 재생(spine-ts 3.6)
- [VA-11 HALL-A](https://waifubartending.com/) (Sukeban Games) · 술집의 디자인, 조주 방식, 주크박스의 원형이며 원작 이미지, 음악, 효과음을 사용했습니다.
- [Fusion Pixel](https://github.com/TakWolf/fusion-pixel-font) · 술집의 픽셀 글꼴
- [im@sparql](https://sparql.crssnky.xyz/imas/), Lantis, ふじわらはじめ, imas-db, wikiwiki · 세계관에 반영된 아이돌, 음반, 공연 자료
- [OpenStreetMap](https://www.openstreetmap.org/copyright) 기여자 (ODbL), [Wikidata](https://www.wikidata.org/) · 피드에 표시하는 실제 장소의 이름과 좌표
- [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) · 피드와 대화에 쓰이는 날씨 정보
- [QWeather](https://www.qweather.com/) · 프로듀서의 도시와 현지 기상특보
- [LINUX DO](https://linux.do/) · 프로젝트 개발과 운영에 도움이 된 커뮤니티의 경험 공유

<div align="center">

---

<sub>*THE iDOLM@STER SHINY COLORS*와 등장 캐릭터의 저작권은 ©Bandai Namco Entertainment Inc.에 있습니다. 이 프로젝트는 권리자와 무관한 비공식 팬 프로젝트이며 캐릭터는 AI가 연기합니다.<br>*VA-11 HALL-A*와 해당 이미지, 음악, 효과음의 저작권은 ©Sukeban Games에 있습니다.</sub>

</div>

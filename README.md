# 설교 원고 → ProPresenter 자막

설교 원고 PDF에서 **밑줄, 빨간 글씨, 파란 글씨, 형광펜**으로 표시한 부분을 읽어서
성경구절 통자막, 하단자막, 추가 통자막으로 나누고, ProPresenter에서 바로 가져올 수 있는
`.probundle`(또는 `.pro`) 파일을 만듭니다. ProPresenter가 설치되지 않은 컴퓨터나 웹에서도 동작합니다.

```
원고 PDF ──(자막 추출)──▶ 자막 데이터(.자막.json) + 미리보기 ──(번들 생성)──▶ .probundle / .pro
                                                        ▲
                                         교회 견본 번들(지난주 자막)
```

## 웹앱 쓰는 법

화면은 휴대폰에서도 쓸 수 있게 가운데 한 단으로 되어 있고, 위에서 아래로 진행합니다. 자세한 설명은 화면에 없고 이 문서에 있습니다.

1. **원고**: 원고 종류(**다윗공동체** / **성인예배**)를 고르고 원고 PDF를 올립니다(고친 `.자막.json`도 같은 곳에 올리면 됩니다). HWP 원고는 한글에서 `파일 → PDF로 저장하기`로 PDF를 만드세요.
   표시가 들어간 **샘플 원고로 해보기**로 바로 시험할 수 있고, **표시 규칙**을 누르면 짧은 규칙표가 나옵니다.
2. **미리보기**: 자막 종류별 장 수와 슬라이드 미리보기가 나옵니다. "확인 필요" 자막은 맨 위에 모입니다.
3. **ProPresenter 파일**: **자막 파일 만들기**를 누르고, 받은 `.probundle`을 ProPresenter에서 열거나(`파일 → 가져오기`) 공유폴더에 넣습니다.
   견본은 **옵션**의 "견본 번들 · 프로젝트 파일"에 올립니다. 교회 ProPresenter에서 지난주 설교 자막을 `파일 → 내보내기`로 내보낸
   `.probundle`(또는 `.pro` 프로젝트 파일)을 올리면 그 글꼴·배경·외형에 맞춰 만듭니다. 하단자막 한 장과 성경구절 한 장만 있으면 됩니다.
   견본이 없으면 **샘플 견본**으로 만듭니다.

**옵션**(선택): 견본 번들·프로젝트 파일, 본문 봉독 자막(성경 본문을 한 줄에 한 절씩 붙여넣기), 이미지 슬라이드(`그림1.jpg` 등 올리기),
프레젠테이션 이름과 외형 이름 바꾸기, 저장 형식(번들 / .pro / 둘 다).

## 원고 표시 규칙

| 원고 표시 | 자막 |
|---|---|
| 밑줄 + `(1절) -`, `(요한복음 1장 1절, 14절) 1절 - … 14절 - …`, `(롬 3:24) 24절 -`, `(시 116:12-14, 개역개정)`, `(사사기 9장 23a절)` 등으로 시작 | 성경구절 통자막 |
| 그 밖의 밑줄 | 하단자막 (2줄 넘으면 2장으로, 3항목 이상 번호 목록이거나 그래도 넘치면 통자막) |
| 파란 글씨 (짧은 진행 표시 괄호 제외) | 추가 통자막 (빨간 강조 유지, 가운데 정렬) |
| 밑줄·통자막 안의 빨간 글씨 | 자막 안의 강조색 |
| 빨간 `[그림1 ON/OFF]`, `(그림2,3 ON/OFF)`, `[지도 ON/OFF]`, `[그림1]` | 이미지 자리 |
| 파란 `(반주)` 같은 짧은 괄호 | 진행 표시 (자막 아님) |
| 노란 형광펜 | 첫 줄은 설교 제목(자막 아님), `#1. …` 대지 제목은 하단자막 |
| 밑줄 없이 빨간 글씨만 | 하단자막 + "확인 필요" |

원고 첫 줄이 `261213_주일예배_요한복음 1:1-5_설교 제목` 형식이면 날짜, 예배, 본문을 알아봅니다.
`(1절)`처럼 책 이름이 없으면 제목의 본문 책과 장으로 봅니다. 성경구절은 절마다 빈 줄 한 줄을 띄웁니다(`theme.json`의 `verse.blank_line_between_verses`).

## 성인예배 모드

원고 칸 위에서 **성인예배**를 고르면 성인예배 원고 규칙으로 뽑습니다. 빨간 글씨만 자막이 되고, 나머지는 다윗공동체 모드와 같습니다.

| 원고 표시 | 자막 |
|---|---|
| 빨간 글씨 (짧은 것) | 하단자막 (2줄까지) |
| 빨간 글씨 (긴 것) | 통자막 |
| 빨간 글씨가 절 번호로 시작 (`3 …`, 여러 절은 줄마다 `5 …` `6 …`) | 성경구절 통자막 (책·장은 원고의 `본문:` 줄에서) |
| 빨간 글씨가 `[롬5:1-2, 우리말성경]`처럼 출처로 시작 | 성경구절 통자막 |
| 빨간 글씨 속 밑줄 | 자막 안의 강조색 |
| 검은 글씨 밑줄 | 자막 아님 |

견본도 **성인예배 번들**(지난주 성인예배 자막을 내보낸 `.probundle`)을 올리세요. 글꼴 크기·강조색·글상자 크기는
`extractor/theme_adult.json`, 분류 규칙은 `extractor/config_adult.json`에 있습니다.
하단자막 견본 슬라이드에 안 쓰는 글상자가 더 붙어 있어도 되고, 글자는 첫 글상자에만 넣습니다.

## 개인 파일은 레포에 없습니다

이 레포는 공개입니다. 다음 파일은 `.gitignore`로 막혀 있어 올라가지 않습니다.

- 설교 원고 (`*.pdf`, `*.hwp` …)
- 교회 견본 번들과 출력물 (`*.probundle`, `*.pro`)
- 교회 배경 이미지와 사진 (`*.png`, `*.jpg` …)
- 실제 설교로 만든 결과물 (`*.자막.json`, `*.미리보기.html`, 정답표)

시험은 코드로 만든 **샘플 원고**(`extractor/sample_pdf.py`)와 **샘플 견본**(`ppgen/sample_template.py`)으로 돌아갑니다.
웹앱에 올린 파일은 서버에 저장되지 않고 처리하는 동안만 메모리와 임시 폴더에 있습니다.

## 내 컴퓨터에서 실행

Python 3.11 이상이 필요합니다.

```bash
pip install -r requirements.txt
streamlit run app.py
```

교회 견본을 `templates/` 폴더에 넣어 두면 매번 올리지 않아도 자동으로 씁니다(이 폴더는 깃에 올라가지 않음).

### 명령줄

```bash
python extractor/proauto.py 원고.pdf                 # 자막 데이터 + 미리보기
python -m ppgen make 원고.pdf                        # 원고 PDF에서 바로 번들까지 (견본: templates/)
python -m ppgen make 원고.자막.json --template 견본.probundle --format both
```

`python -m ppgen review`(ProPresenter API 썸네일 검수)와 `python -m ppgen deliver`(공유폴더 복사, 백업)도 있습니다.

## 규격 바꾸기

- `extractor/theme.json`: 글꼴, 글자 크기, 자막 상자 폭, 한 장 최대 줄 수, 줄 간격, 정렬, 강조색.
  자막 추출(줄/장 나누기)과 번들 생성이 같은 파일을 읽습니다. `"propresenter"` 블록으로 생성기 설정(외형 이름, 저장 형식 등)도 바꿀 수 있습니다.
- `extractor/config.json`: 원고 표시를 자막 유형으로 바꾸는 규칙과 글자 폭 추정치.
  실제 화면에서 자막이 넘치면 `char_em.hangul`을 조금 올리고, 너무 일찍 줄이 바뀌면 내리세요.
- 자막 데이터 형식은 `extractor/schema.json`(`proauto.subtitles/v1`)에 있습니다.

## 웹에 올리기 (Streamlit Community Cloud, 무료)

1. [share.streamlit.io](https://share.streamlit.io)에 GitHub 계정으로 로그인합니다.
2. **Create app → Deploy a public app from GitHub**에서 이 레포, 브랜치 `main`, 파일 `app.py`를 고릅니다.
3. Advanced settings에서 Python 3.12를 고르고 **Deploy**를 누릅니다.

Community Cloud 앱은 12시간 동안 방문이 없으면 잠듭니다. 그래서 GitHub Actions의 **웹앱 깨우기**
(`.github/workflows/keep-awake.yml`)가 4시간마다 헤드리스 브라우저로 앱을 열고, 잠들어 있으면 깨우기 버튼을 누릅니다
(`tools/keep_awake.py`). 바로 깨우려면 레포의 Actions 탭 → 웹앱 깨우기 → **Run workflow**를 누르세요.
앱이 끝내 안 뜨면 실행이 실패로 끝나고 GitHub가 메일을 보냅니다. 앱 주소가 바뀌면 `tools/keep_awake.py`의 `DEFAULT_URL`을 고치세요.

## 시험

```bash
pip install -r requirements-dev.txt
python -m pytest
```

교회 견본과 정답표로 비교하는 시험은 파일이 있을 때만 돕니다:
`PROAUTO_TEMPLATE=견본.probundle PROAUTO_ANSWER_KEY=정답.json python -m pytest`

## 알려진 한계

- ProPresenter 파일 형식은 공개된 비공식 구조 정보([greyshirtguy/ProPresenter7-Proto](https://github.com/greyshirtguy/ProPresenter7-Proto), MIT)로 읽고 씁니다.
  ProPresenter 18.4에서 만든 견본으로 맞췄으니, ProPresenter를 업데이트하면 샘플 하나로 다시 확인하세요.
- 줄바꿈은 실제 글꼴 없이 글자 폭을 추정해서 계산합니다(Apple SD Gothic Neo Bold 기준). 글자 넘침은 교회 Mac에서 최종 확인하세요.
- 샘플 견본은 흐름 시험용입니다. 실제 예배용 파일은 교회 견본으로 만드세요.

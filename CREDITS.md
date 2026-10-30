# 出典とライセンス上の注意

このスキルは、下記の公開資料を調査し、そこから得た考え方・手順・分類を参考にしたうえで、文面・構成・例文のすべてを新たに書き下ろしたものである。元資料の文章は転載していない。足りない部分（日本語の文体論、表記と投稿先の体裁、LLM 固有の失敗モード、長編の状態管理、機械検査、数え上げの検算など）は独自に設計した。lint の初期閾値は、青空文庫の公開作品 33 本の計量（本文は保存せず集計値のみ使用）で人間の分布と照合している。

## 参考にした資料

| 資料 | 作者 | ライセンス | このスキルが学んだ主な考え方 |
|---|---|---|---|
| japanese-tech-writing（gist） | k16shikano | Unlicense と表記 | LLM 口調の機能的な定義、翻訳調の判定、過剰修正を防ぐ安全弁 |
| cognitive-rhythm-writing（gist） | k16shikano | 表記なし | 「状況を更新する文か、文書を更新する文か」の判定、未回収の緊張の管理、装置名の漏出検査 |
| [fiction-prose-jp](https://github.com/MetamoL/fiction-prose-jp) | MetamoL | 独自（自分用の改変は可、再配布・転載・実質的部分の組み込みは禁止） | 短文と語り手の声、判断文の点検、書き出す前の状態宣言、点検完了の定義、測れるものは機械に任せる分業 |
| [japanese-creative-writing](https://github.com/tanaka-naoki/japanese-creative-writing) | tanaka-naoki | MIT | モード分け、怪談の作法 |
| [novel2hermes_jp](https://github.com/kgmkm/novel2hermes_jp) | kgmkm | MIT | 執筆前後の三段検証、人物の知識状態、世界制約リスト、感情強度の設計、レビュー指摘の必須要件 |
| [novel2agent-jp](https://github.com/kgmkm/novel2agent-jp) | kgmkm | MIT | proposed / confirmed の二段階確定、決定論的なコンテキストパック、却下案の記録、保存事故の検出 |
| [awesome-novel-agent](https://github.com/modoojunko/awesome-novel-agent) | modoojunko | GPL-3.0 | 場面種別の技法カードと絞り込み、AI 臭の層別整理と境界事例、短編の執筆契約、盲検読者、人物の層設計 |
| [AI臭い文章とは何なのか](https://speakerdeck.com/nasuvitz/ai-kusai-bunshou-toha-nanina-no-ka)（2026-09-28） | Kiminori Yokoi（nasuvitz） | 公開ページに教育用途の案内あり。再配布ライセンスの明示は確認できず（2026-10-01） | 本文から意味を読み取れるかの確認と、曖昧な批評を具体的な指摘へ直す観点。強調の読点（K29）と短い対句（K30）への着目。小説への適用手順と省略を残す境界は本スキルで設計 |
| [yomiyasu](https://github.com/nanaism/yomiyasu/tree/b8ddf6e5c044d7a3e24ae5db64852465e7bd6cd3) | nanaism | MIT | 構文を直す際の意味保持、根拠のない情報の追加防止、文脈に合う用語を残す判断、抽象の質感語・比喩動詞・和欧文間の空白・絵文字を拾う観点。追加で、修飾・条件・並列・文の働きの点検、声と熱量の保護、補足の根拠、差分の候補と提出稿の検査記録を分ける運用を参照。小説向けの語彙（K27・K28）、照合例、差分検査の実装は本スキルで書き下ろし |

| [AI臭は語彙よりリズムに出る](https://zenn.dev/coji/articles/natural-japanese-ai-smell-lint)（2026-07-13）、[natural-japanese](https://github.com/coji/natural-japanese)、[推敲の比較](https://gr30zia9wv.artifactshare.link/) | Coji Mizoguchi（coji） | 記事・比較ページは表記なし。natural-japanese は MIT（2026-10-30 確認） | AI 臭は語彙より文長と段落構造の均質さに出るという実測、体言止めの全廃や文頭の反復を AI 臭と見なさない反転、lint を判定器にしない運用。比較ページからは、誇張語や前置きの文を消す推敲が意味の変化と判定された事例。閾値・コード・辞書は転用せず、本スキルの評価出力と青空文庫の作品で照合した（`docs/dev/ai-smell-sources-update-2026-10-30.md`） |
| [AIが書いた日本語から「AI臭さ」を消すスキルと、採点スクリプトを公開します](https://qiita.com/Rapls/items/b98b09ec57c7e4b7be05)（2026-08-24） | Rapls | 表記なし | 断定と伝聞の向きが逆になる型、反応の温度が両端に寄る型、直しすぎの検査、「同じ人の癖か、同じ道具の癖か」で直し方を点検する考え方。採点と語彙表は取り込んでいない |
| [ドキュメントのAI臭を消す方法](https://zenn.dev/tabayashi/articles/how-to-deodorize-ai-writing)（2026-08-27、更新 10-05） | Shinichiro Tabayashi | 表記なし | 表層の印と中身の区別、脱臭しすぎによる二次的な癖、閾値を自分の文章で測り直すこと、AI 文章の検出器の誤判定についての報告の紹介 |
| [textlint-rule-preset-ai-writing](https://github.com/textlint-ja/textlint-rule-preset-ai-writing) | azu ほか | MIT | 表現ではなく構造を縛る設計。技術文書向けの規則は小説に取り込んでいない |

ほかに、方針の照合に次の資料を読んだ（いずれもライセンスの表記なし。具体的な規則・文面は取り込んでいない）: minorun365「あなたの技術ブログの「AI臭さ」を抜くスキル公開します」（Qiita、2026-07-13）、yuhei「その文章、なんで AI が書いたってわかるんだろう？」（Zenn、2025-11-30）、todesking「AIっぽさはどこからくるのか」（Zenn スクラップ、2026-04-09）、kyosukehiguchi「「AI臭い」と言われるけど、AIだし、どうすりゃいいんだよ」（Zenn、2026-04-06）、guitarrapc「textlintでAI的な文章になっていないかチェックする」（2025-12-15）、zephel01「note / Qiita / Zenn を1本のリポジトリで書き分ける」（Zenn、2026-04-18）、飯田一史『文章からAIくささを消す方法』の「はじめに」（The Letter、2026-07-24）。採否と理由は `docs/dev/ai-smell-sources-update-2026-10-30.md`。

各作者に感謝する。

yomiyasu は 2026-10-01 に [30ee6041 版](https://github.com/nanaism/yomiyasu/tree/30ee6041c328ce21d38a7963f667e079a93d7a12)の `SKILL.md`、`references/gemini-syntax.md`、`references/domains/essay.md`、`references/slop-catalog.md`、`LICENSE` を確認した。2026-10-11 に [373356eb 版](https://github.com/nanaism/yomiyasu/tree/373356eb874af5184962c88e925ea7eb58450318)の `README.md`、`skills/yomiyasu/SKILL.md`、`scripts/yomiyasu_diff.py` の概要・検出分類、`LICENSE` を追加で確認した。

2026-10-16 に、最新版 v2.0.0 公開後の修正を含む表の版（`b8ddf6e`）を取得した。`CHANGELOG.md` の v2.0.0 の概要と互換性・追加機能、`skills/yomiyasu/SKILL.md` の意味保持・読点・検査・提出前照合、`references/fact-recovery.md` の根拠と補足の条件、`references/persona.md`・`audience.md`・`review-points.md` の関連箇所、`LICENSE` を確認した。採否と検証は `docs/dev/yomiyasu-update-2026-10-16.md`。

2026-10-16 の差分検査と検査記録は、小説の原文行と引用・作中文書を残す用途に合わせて独自に実装し、参照元のコード・辞書・例文は転用していない。技術・業務文向けの文長目安や比喩の平易化を小説全般の規則にはせず、発話行為・語りの距離・情報の開示順を保つ照合へ置き換えた。資料からの補足も、作者の設定を本文の既知へ混ぜない条件を付けた。検査記録は保存済みの二稿に任意で使う形にし、会話だけの掌編へファイル作成を強制していない。参照元が紹介する研究・計量結果を、本スキルの小説向け閾値や改善効果の検証根拠にはしていない。

2026-10-30 に、[29d67ccb 版](https://github.com/nanaism/yomiyasu/tree/29d67ccb05e370b5958d72920a9cd1aa829dee80)（v2.5.0）までの `CHANGELOG.md` の 2.0.1〜2.5.0 を確認した。推敲で読点が増える傾向の測定と、原文にない人や担当を足した文を差分に示す考え方を参照し、小説向けの「読点が増えた」「原文にない人物の呼び名」の節を `novel_diff.py` に独自に実装した。技術文書向けの直訳語・擬人化・見出し・スライドの規則と `allowed-tools` は取り込んでいない。

## 再配布について

- 文面・構成・例文はすべて書き下ろしで、元資料の文章は含めていない（公開前に、元資料との文字 n-gram の重なりを機械的に確認し、句レベルで一致した数箇所も言い換えた）。学んだのは考え方・手順・分類であり、各資料の著作物そのものは再配布していない。
- このリポジトリには現時点でライセンスを付けていない。再利用の条件はリポジトリの所有者が決める。fork や再配布をする場合は、各資料のライセンス（特に fiction-prose-jp の再配布禁止条項と awesome-novel-agent の GPL-3.0）との関係を、それぞれの責任で確認すること。
- 投稿サイトの記法・字数の数え方・生成 AI 利用の申告ルール、公募の応募規定は変わる。`references/notation.md` の記載は 2026 年 9 月時点の確認内容であり、投稿・応募の前に必ず最新の公式情報を確認すること。
- 生成 AI で書いた本文は、投稿サイトによっては申告が必要で、公募によっては応募対象外になる。利用者自身が各規定に従うこと。

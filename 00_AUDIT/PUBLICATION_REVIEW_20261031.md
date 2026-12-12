# Physical AI 応用1 — GitHub 公開前監査（2026-10-31）

## 結論
- **提出コード構成：PASS（静的確認）**。LiDAR単独・AI活用１・AI活用２の３系統と、動画編集コードを収録。
- **ファイル整合性：PASS**。元ZIP 46ファイル、ZIP解凍検査 PASS、元のSHA-256一覧45件が一致。AI活用２必須8ファイルすべて期待SHA-256と一致。
- **前回提出用コード：PASS**。前回ZIPの実使用ファイル 20件が内容ハッシュ一致で統合。最終走行で未使用の Stage 7 参照コード４本は意図的に対象外。
- **構文・データ形式：PASS**。Python 20本のAST解析、Gazebo XML 3本、NumPyモデル 2個の読込みを確認。
- **公開前の機密パターン検査：検出0件**。メールアドレス、秘密鍵、代表的なAPIキーやGitHubトークン、固定の Windows 個人ユーザーパスは検出されず。ただし完全な秘密情報検出を保証するものではありません。
- **公開前の確認事項：2点**。`83188` が OmniCampus の許可されたアカウント表示名であることを確認すること。Gazeboワールドで参照している TurtleBot3 メッシュ/プラグイン等の外部資産について利用・公開条件を確認すること。
- **実行再現性：未検証**。静的監査のみ。ROS 2 Humble、Gazebo Classic 11、Docker、TurtleBot3関連メッシュ・プラグインはZIPに含まず、既存スクリプトは絶対パスに依存。ZIP単独での再実行は保証されません。
- **完成動画の実映像：未確認**。MP4はこのコードZIPに含まれません。３つの走行区間、2倍速明示、映像中の個人情報有無はYouTube公開前に目視確認が必要です。

## 照合した実行系統
- `01_LiDAR_only/`: LiDAR制御、Guardian、runner、selftest。
- `02_AI_version1/`: AI候補出力、推論モデル、Watchdog、Guardian、起動・記録コード。
- `03_AI_version2/`: ２特徴量AI推論とモデル、runtime_shared、OP459AI launch と実行時必須8ファイル（ハッシュ一致）。
- `04_Gazebo/`: ロボット・AI1/AI2用のワールド定義（外部メッシュを参照）。
- `05_Video_Editing/`: LiDAR/AI1編集、AI2 Gazebo再生、視点調整、LiDAR描画線除去、最終初回提出動画の2倍速結合。
- `06_Evidence_version1/`: 従来版の軽量結果JSON。

## 提出前に読む注意書き
1. `83188` はファイル名・動画タイトル等に登場します。これが提出時に許されるOmniCampusアカウント名であることを確認してください。
2. メッシュ `.dae` の実体や外部ライブラリはZIPには含まれません。外部資産のライセンスと引用元を別途確認してください。コードに独自ライセンスを勝手に設定していません。
3. `README.md` に記載のとおり、元の実行スクリプトは履歴保存用であり、そのまま実行する設計ではありません。実機動作不可・シミュレーション環境のみが対象です。
4. 外部ソース改変と再配布の権利関係は自動スキャンだけでは確定できません。自作・ChatGPT生成コードと第三者コードを混同しないでください。
5. 公開するのは、修正済みZIPの展開内容のみ。元のPC環境や実行ログ、状態記録、MP4を無差別に追加しないでください。

## 監査メタデータ
- 検査対象：`PAI_ThreeRuns_GitHub_FINAL_20261031_063301.zip`
- 元ZIP SHA-256：`6a3ca8c4d329c09577b10e356ef63f093f2a0fd92bc8846b01fe107891f31135`
- 元ZIP収録件数：46
- 必須AI2ファイル：8/8 SHA-256一致
- Python AST：20/20 PASS
- XML：3/3 PASS
- 学習済みモデル：2/2形式検査PASS
- 前回ZIP実使用ファイル：20/20一致
- 公開用ZIPでは初回監査時は元の46ファイルを変更せず、`.gitignore` と監査文書・追加ハッシュ一覧のみ追加。


## Public ID display revision (2026-10-31)
- The current public copy replaces the account-name-derived video titles/output filename references with OmniCampus account ID `83188`.
- This change affects only presentation labels, output name references and the audit narrative; it does not modify LiDAR control, trained AI models, AI2 runtime exact sources, Guardian logic, Gazebo worlds or safety parameters.
- The files changed for display privacy no longer have the same byte-level SHA-256 fingerprints as the historical original source; refer to `00_AUDIT/ID83188_REPLACEMENTS.csv`.
- Videos and report PDF are separate artifacts and should be checked independently for on-screen personal information.

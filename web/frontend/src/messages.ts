// Translate display messages at the browser boundary while preserving API diagnostics.
const messages = new Map<string, string>([
  ['This login ID is registered or pending.', 'このログインIDは登録済みか承認待ちです。'],
  ['Could not send the approval request.', '承認依頼を送信できませんでした。後でもう一度お試しください。'],
  ['Invalid or expired approval link.', 'このリンクは無効か期限切れです。'],
  ['Check the account form.', '入力内容を確認してください。'],
  ['Sign in required.', 'ログインしてください。'],
  ['Administrator access required.', '管理者権限が必要です。'],
  ['This login ID is already registered.', 'このログインIDは使用済みです。'],
  ['Incorrect login ID or password.', 'ログインIDまたはパスワードが違います。'],
  ['Incorrect master password.', 'マスターパスワードが違います。'],
  ['Use a different master password.', '別のマスターパスワードを入力してください。'],
  ['Too many account requests. Try again later.', '操作が多すぎます。しばらくしてからお試しください。'],
  ['Use HTTPS to sign in from another device.', 'ログインにはHTTPS接続が必要です。'],
  ['Set TYPESAFE_API_KEY on the server.', 'TypeSafe JevのAPIキーが未設定です。'],
  ['Set KAGOPITA_OPENJEV_URL to enable local recognition.', 'Local OpenJevの接続先が未設定です。'],
  ['Local OpenJev is offline. Start the model server and refresh model status.', 'Local OpenJevを起動し、状態を更新してください。'],
  ['Could not reach local OpenJev. Start the model server and check KAGOPITA_OPENJEV_URL.', 'Local OpenJevに接続できません。起動状態を確認してください。'],
  ['Local OpenJev timed out. Check the model server and try again.', 'Local OpenJevがタイムアウトしました。'],
  ['Local OpenJev returned invalid JSON.', 'Local OpenJevの応答が不正です。'],
  ['OpenJev accepts images up to 5 MB each.', 'Local OpenJevでは写真1枚につき5 MBまでです。'],
  ['Register product photos and prices first.', '商品の写真と単価を登録してください。'],
  ['Some products are missing reference photos. Add them in the catalog.', '写真未登録の商品があります。'],
  ['Could not read the registered product photos.', '登録済みの写真を読み込めません。'],
  ['The images exceed the recognition request size limit.', '写真の容量が上限を超えています。'],
  ['Jev timed out. Take another photo and try again.', 'TypeSafe Jevがタイムアウトしました。撮り直してください。'],
  ['Could not obtain a response from the Jev API.', 'TypeSafe Jevから応答がありません。'],
  ['Invalid Jev response format. The total could not be calculated.', '応答が不正なため、合計を計算できません。'],
  ['Check for overlapping items, unregistered products or a poor camera view.', '商品の重なり、未登録商品、撮影状態を確認してください。'],
  ['Locations are available for up to 30 items. Check the quantities.', '位置表示は30点までです。数量を確認してください。'],
  ['Could not locate the products. Review the estimate and take another photo.', '商品の位置を検出できません。明細を確認し、撮り直してください。'],
  ['Outlines unavailable. Use a plain background and leave space between products.', '輪郭を表示できません。無地の背景で商品を離してください。'],
  ['Outlines withheld because this estimate needs review.', '認識結果が未確認のため、輪郭を表示できません。'],
  ['Select a JPEG or PNG image of 8 MB or less.', '8 MB以下のJPEGまたはPNGを選んでください。'],
  ['Only JPEG and PNG images are supported.', 'JPEGとPNGに対応しています。'],
  ['Could not read the image. Try again with a JPEG or PNG.', '画像を読み込めません。JPEGかPNGでお試しください。'],
  ['Enter a nonnegative price in whole yen.', '単価は0円以上の整数で入力してください。'],
  ['Product not found.', '商品が見つかりません。'],
  ['Product photo not found.', '商品写真が見つかりません。'],
  ['This JAN is already registered.', 'このJANコードは登録済みです。'],
  ['The basket contains an unregistered product.', '未登録の商品が含まれています。'],
  ['The maximum quantity per product is 99.', '1商品につき99点までです。'],
  ['Member daily recognition limit reached.', '本日の認識は1人10回までです。日本時間の午前0時に再開します。'],
  ['Site daily recognition limit reached.', 'サイト全体の認識は本日30回に達しました。日本時間の午前0時に再開します。'],
  ['Local OpenJev is disabled on this deployment.', 'この環境ではLocal OpenJevを利用できません。'],
  ['Photo request exceeds 4 MiB.', '送信データが4 MBを超えています。小さい写真を選んでください。'],
  ['Select a JPEG or PNG image of 4 MB or less.', '4 MB以下のJPEGまたはPNGを選んでください。'],
  ['Cloud storage is temporarily unavailable.', 'データに接続できません。しばらくしてからお試しください。'],
  ['A captured frame is already being analyzed.', '認識中です。しばらくお待ちください。'],
  ['Cross-origin writes are disabled', 'この接続元からは変更できません。'],
  ['Check the CSV contents.', 'CSVの内容を確認してください。'],
  ['Choose a nonempty CSV file of 2 MB or less.', '2 MB以下の空でないCSVを選んでください。'],
  ['Use a UTF-8 or CP932 (Windows Shift-JIS) CSV file.', 'UTF-8またはCP932のCSVを使用してください。'],
  ['Use exactly the five template columns without duplicate or extra headers.', 'ひな形の5列を重複なく指定してください。'],
  ['The number of columns differs from the header.', 'ヘッダーと列数が一致しません。'],
  ['UNIT_PRICE must be a whole yen amount without currency symbols or decimals.', '単価は通貨記号や小数点を入れず、整数で入力してください。'],
  ['The CSV contains no product rows.', 'CSVに商品データがありません。'],
  ['Invalid CSV syntax. Check quotation marks and field lengths.', 'CSVの形式が不正です。引用符や項目の長さを確認してください。'],
  ['This preview has expired or was already applied. Preview the CSV again.', '有効期限切れ、または取込済みです。再度プレビューしてください。'],
  ['The catalog has changed since the preview. Preview the CSV again.', '商品が更新されました。再度プレビューしてください。'],
  ['The import contains duplicate JANs.', 'JANコードが重複しています。'],
  ['Could not back up or save the catalog. Check server disk space and file permissions.', '商品マスターを保存できません。空き容量と権限を確認してください。'],
]);

const productWarnings = [
  [': Verify the quantity manually.', '：数量を確認してください。'],
  [': Location omitted because the quantity is uncertain.', '：数量が未確認のため位置を省略しました。'],
  [': Location omitted because it is uncertain.', '：位置を特定できません。'],
  [': Overlapping locations returned. Duplicate outline omitted.', '：重複する輪郭を省略しました。'],
] as const;

export function serverMessage(message: unknown, fallback: string): string {
  if (typeof message !== 'string') return fallback;
  const translated = messages.get(message);
  if (translated) return translated;

  for (const [suffix, label] of productWarnings) {
    if (message.endsWith(suffix)) return message.slice(0, -suffix.length) + label;
  }
  const status = message.match(/^(?:Jev API request failed \(HTTP (\d+)\)|OpenJev rejected the request \(HTTP (\d+)\)|Local OpenJev returned HTTP (\d+)\.)/);
  if (status) return `モデルに接続できません（HTTP ${status[1] ?? status[2] ?? status[3]}）。`;
  const productLimit = message.match(/^This recognition trial supports up to (\d+) product types\.$/);
  if (productLimit) return `認識できる商品は最大${productLimit[1]}種類です。`;
  const importLimit = message.match(/^Each import supports up to (\d+) products\.$/);
  if (importLimit) return `一度に${importLimit[1]}件まで取り込めます。`;
  const duplicateRow = message.match(/^(\d+): this earlier row has the same JAN\.$/);
  if (duplicateRow) return `${duplicateRow[1]}行目とJANコードが重複しています。`;
  if (message.startsWith('Check the input format:')) return '入力内容を確認してください。';
  return fallback;
}

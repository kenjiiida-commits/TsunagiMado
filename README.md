# つなぎ窓（TsunagiMado）

Ubuntu で Wi-Fi が使えないときに、Wi-Fi チップを調べて、合うドライバーをボタン1つで入れるソフトです。
Windows から Ubuntu に来た人が最初につまずきやすい「Wi-Fi がつながらない」を助けます。

![つなぎ窓の画面](docs/screenshot-1-start.png)

## できること
- パソコン内蔵の Wi-Fi（PCI）と USB 子機を見つけて、チップの種類を表示
- 状態を4つに分けて説明：動いている／電波がオフ／ファームウェア不足／ドライバーなし
- Ubuntu 公式のおすすめ（ubuntu-drivers）と、つなぎ窓の知識（Intel・Broadcom・Realtek・MediaTek・Qualcomm）から候補を表示
- ボタン1つでインストール（パスワード入力あり）、電波オフの解除
- セキュアブート時の注意（MOK の登録）を案内し、必要なら端末で入れる
- 「診断結果をコピー」で、人に相談するための情報を貼り付けられる

### ネットがないときの備え（v0.2.0）
Wi-Fi がつながらない人は、ドライバーを取ってくるネットもありません。そこで3つの方法を案内します。
1. **スマホの USB テザリング**（Android / iPhone の手順つき）
2. **LAN ケーブル**（LAN 端子がないときは USB LAN アダプター）
3. **USB メモリで持ち込む**：このパソコンに必要なファイルだけを調べて「ダウンロード表」を USB メモリに書き出し、
   別のパソコン（Windows・Mac でも可）でダウンロード → 戻って「USB メモリから入れる」。
   入れる前にファイルがそろっているか、中身が正しいかを確かめます。

![ネットがないとき](docs/screenshot-2-offline.png)

### お試しモード（v0.2.0）
Wi-Fi が使えているパソコンでも、「つながらない状態」から 調べる → 案内 → インストール → 再起動 → つながる
までの流れを最後まで見られます。本物のドライバーは入れず、パソコンの設定も変えません。紹介や練習に使えます。

- 場面は2つ：ノートパソコンの内蔵 Wi-Fi（Broadcom）／USB 子機（Realtek）
- 起動方法：画面右上の「お試しモード」ボタン、アプリのアイコンを右クリック →「お試しモード」、
  または端末で `tsunagimado --demo`（`--demo=pci` / `--demo=usb` で場面を直接指定）

| お試しモードの選択 | インストール中 | つながった！ |
|---|---|---|
| ![](docs/screenshot-0-demo.png) | ![](docs/screenshot-3-install.png) | ![](docs/screenshot-4-connected.png) |

## インストール
[Releases](https://github.com/kenjiiida-commits/TsunagiMado/releases) から `tsunagimado_x.y.z_all.deb` をダウンロードして、
```
sudo apt install ./tsunagimado_0.2.0_all.deb
```
アプリ一覧の「つなぎ窓」から起動します。

## 自分で DEB を作る
```
./build_deb.sh
```

## ライセンス
MIT License © 2026 飯田顕治

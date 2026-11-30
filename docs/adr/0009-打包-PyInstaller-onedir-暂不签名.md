# 0009 打包 PyInstaller onedir，暂不签名

背景：Windows 是主平台，要能双击运行。

决定：PyInstaller `--onedir`；不做签名/公证；文档写清 SmartScreen 与 macOS `xattr` 的处理。

理由：见 docs/10；onefile 首启慢；签名需要证书与流程（用户明确“能通就行”）。

后果：首次运行有安全提示；企业环境可能被策略拦截。

何时重审：需要企业分发或上架时（证书 + 签名 + 可选 MSIX）。

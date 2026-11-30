# 0012 测试：进程内 asyncssh 夹具 + 真窗口可见性检查

背景：不想依赖网络、真设备或手工点。

决定：集成测试用 asyncssh 在进程内起“假设备”服务端（shell/exec/direct-tcpip 都支持）；UI 用真窗口 + `isVisible()/isExposed()` 判据（offscreen 的 isExposed 会假绿）。

理由：spike 已验证可行（见 docs/16）；真窗口判据是 Axon 上踩过“假绿”后的结论。

后果：夹具代码要维护（设备命令集）；Windows CI 才能跑 UI 真窗口。

何时重审：需要硬件在环（串口/真实交换机）时，加可选的真机 job。

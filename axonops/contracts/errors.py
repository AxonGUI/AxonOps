"""由 tools/gen_contracts.py 从 contracts/errors.json 生成，不要手改。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ErrorInfo:
    code: str
    message: str
    action: str


FAMILIES: dict[str, str] = {
    "AI": "AI 与工具",
    "AUT": "自动化",
    "CON": "连接与会话",
    "DAT": "数据与文档",
    "PLG": "插件",
    "TRM": "终端与协议",
    "XFR": "文件传输",
}

ERRORS: dict[str, ErrorInfo] = {
    "AX-CON-01": ErrorInfo(
        "AX-CON-01", "连接失败（DNS/端口/拒绝）", "检查主机名与端口；用网络工具箱的端口扫描确认可达"
    ),
    "AX-CON-02": ErrorInfo(
        "AX-CON-02", "认证失败", "核对用户名/口令或私钥；检查设备是否限制来源 IP"
    ),
    "AX-CON-03": ErrorInfo(
        "AX-CON-03", "主机密钥不匹配", "确认设备是否重装；确认后手动更新 known_hosts"
    ),
    "AX-CON-04": ErrorInfo(
        "AX-CON-04", "连接超时", "检查跳板链与网络路径；调大 session.connect_timeout"
    ),
    "AX-CON-05": ErrorInfo("AX-CON-05", "连接被断开", "检查空闲超时与保活配置；断线后可从会话重建"),
    "AX-TRM-01": ErrorInfo(
        "AX-TRM-01", "本地终端需要 ConPTY", "升级到 Windows 10 1809 以上；或改用 SSH 会话"
    ),
    "AX-TRM-02": ErrorInfo("AX-TRM-02", "串口被占用", "关闭占用该 COM 口/设备的程序后重试"),
    "AX-TRM-03": ErrorInfo("AX-TRM-03", "解码失败", "切换终端编码（UTF-8 / GB18030）后重放该段"),
    "AX-TRM-04": ErrorInfo(
        "AX-TRM-04",
        "输出被截断（背压保护）",
        "降低刷新频率或增大 terminal.scrollback；完整输出见会话日志",
    ),
    "AX-XFR-01": ErrorInfo("AX-XFR-01", "传输失败", "查看队列详情；断点续传可恢复"),
    "AX-XFR-02": ErrorInfo("AX-XFR-02", "校验不一致", "重传该文件；若持续不一致检查链路或磁盘"),
    "AX-XFR-03": ErrorInfo("AX-XFR-03", "磁盘空间不足", "清理工作区或改下载目录"),
    "AX-AUT-01": ErrorInfo(
        "AX-AUT-01",
        "脚本收集失败（collection error）",
        "看 stdout.log；通常是 import 或 fixture 缺失",
    ),
    "AX-AUT-02": ErrorInfo("AX-AUT-02", "用例超时", "调大 timeout_s 或拆分用例"),
    "AX-AUT-03": ErrorInfo("AX-AUT-03", "运行被取消", "已产生的部分结果保留在 runs/ 下"),
    "AX-PLG-01": ErrorInfo("AX-PLG-01", "插件版本不兼容", "插件要求 api 1.x，升级插件或主程序"),
    "AX-PLG-02": ErrorInfo(
        "AX-PLG-02", "插件 activate 抛异常", "插件已被禁用；查看 logs/plugin-<id>.log"
    ),
    "AX-PLG-03": ErrorInfo("AX-PLG-03", "插件清单无效", "按 docs/07 的 schema 修正 plugin.json"),
    "AX-AI-01": ErrorInfo("AX-AI-01", "未配置 provider", "在设置 → AI 里填写端点与密钥"),
    "AX-AI-02": ErrorInfo("AX-AI-02", "AI 请求被用户拒绝", "无（这是确认门的正常结果）"),
    "AX-AI-03": ErrorInfo("AX-AI-03", "超出本次预算", "清理对话或调大 ai.token_budget"),
    "AX-AI-04": ErrorInfo(
        "AX-AI-04", "工具调用被策略拦下", "该工具被关闭或需要确认；主窗口里确认后重试"
    ),
    "AX-DAT-01": ErrorInfo("AX-DAT-01", "文档格式版本不支持", "用更新版本打开；或导出为源文本"),
    "AX-DAT-02": ErrorInfo("AX-DAT-02", "文件被占用", "关闭占用程序（OneDrive/杀软/编辑器）后重试"),
    "AX-DAT-03": ErrorInfo(
        "AX-DAT-03", "迁移失败", "从备份包恢复；备份在 %APPDATA%\\AxonOps\\backups"
    ),
    "AX-DAT-04": ErrorInfo("AX-DAT-04", "工作区只读", "换可写目录，或以只读模式打开"),
}


def describe(code: str) -> str:
    """给用户看的完整句子：代码 + 现象 + 该做什么。"""
    info = ERRORS.get(code)
    if info is None:
        return code
    return f"{info.code} {info.message}。{info.action}"

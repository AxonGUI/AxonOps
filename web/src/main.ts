import { createApp } from "vue";
import "@xterm/xterm/css/xterm.css";
import App from "./App.vue";
import FloatApp from "./FloatApp.vue";
import "./style.css";

// 同一个前端产物服务两个窗口：`#/float` 只挂对话面板
createApp(location.hash.startsWith("#/float") ? FloatApp : App).mount("#app");

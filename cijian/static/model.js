"use strict";

function renderModelSettings(config) {
  const active = config.mode === "online";
  el.innerHTML = back("#/me", "返回我的") +
    heading("模型设置", "连接支持 Chat Completions 的模型服务。") +
    '<form class="panel model-form" id="model-settings">' +
      '<div class="between"><div><h2>AI 助教</h2><p class="help">练习和词书可随时离线使用。</p></div>' +
        '<span class="pill" id="model-state">' + (active ? "已启用模型" : "本地模式") + '</span></div>' +
      '<label class="checkline"><input id="model-enabled" type="checkbox"' + (config.enabled ? " checked" : "") + '>使用配置的模型</label>' +
      '<label class="field"><span>API 地址</span><input id="model-url" type="url" required maxlength="400" value="' + esc(config.base_url) + '"></label>' +
      '<label class="field"><span>模型 ID</span><input id="model-id" required maxlength="160" value="' + esc(config.model) + '"></label>' +
      '<label class="field"><span>API 密钥</span><input id="model-key" type="password" maxlength="1000" autocomplete="off"></label>' +
      '<p class="help" id="model-key-hint"></p>' +
      '<label class="checkline"><input id="model-clear-key" type="checkbox">清除已保存的密钥</label>' +
      '<details class="model-example"><summary>用 DeepSeek 配置</summary><p class="help">在 DeepSeek 平台创建 API 密钥。这里使用 <code>https://api.deepseek.com</code> 和 <code>deepseek-flash</code>，可一键填写。</p>' +
      '<a href="https://platform.deepseek.com/api_keys" target="_blank" rel="noopener noreferrer">打开 DeepSeek 密钥页 ↗</a></details>' +
      '<p class="help">密钥保存在本机项目目录。测试仅发送一条示例消息。</p>' +
      '<div id="model-result" role="status" aria-live="polite"></div>' +
      '<div class="study-actions"><button class="button" type="button" id="model-preset">填入 DeepSeek 示例</button>' +
      '<button class="button" type="button" id="model-test">测试连接</button><button class="button primary" type="submit">保存设置</button></div>' +
    '</form>';

  const form = $("#model-settings");
  const uri = $("#model-url");
  const model = $("#model-id");
  const key = $("#model-key");
  const clear = $("#model-clear-key");
  const status = $("#model-result");
  const state = $("#model-state");
  const enabled = $("#model-enabled");
  let saved = config;

  const sameProvider = () => {
    try {
      return new URL(uri.value).origin === new URL(saved.base_url).origin;
    } catch {
      return false;
    }
  };

  function showKeyState() {
    const canReuse = saved.has_key && sameProvider();
    key.placeholder = canReuse ? "留空沿用已保存的密钥" : "输入服务商 API 密钥";
    $("#model-key-hint").textContent = canReuse ? "已保存密钥。" : "切换 API 服务商时，请填入对应的密钥。";
    clear.disabled = !saved.has_key;
  }

  $("#model-preset").onclick = () => {
    uri.value = "https://api.deepseek.com";
    model.value = "deepseek-flash";
    enabled.checked = true;
    key.value = "";
    showKeyState();
    key.focus();
  };
  uri.oninput = showKeyState;

  async function submit(test) {
    if (!form.reportValidity()) return;
    const buttons = [...form.querySelectorAll("button")];
    buttons.forEach(button => { button.disabled = true; });
    status.className = "help";
    status.textContent = test ? "正在测试连接…" : "正在保存…";
    try {
      const body = {enabled: enabled.checked, base_url: uri.value, model: model.value,
                    api_key: key.value, clear_key: clear.checked};
      const response = await api(test ? "model/test" : "model", body);
      if (test) {
        status.textContent = response.message;
      } else {
        saved = response;
        state.textContent = response.mode === "online" ? "已启用模型" : "本地模式";
        status.textContent = "已保存，下次使用助教时生效。";
        key.value = "";
        clear.checked = false;
        uri.value = response.base_url;
        model.value = response.model;
        showKeyState();
      }
    } catch (error) {
      status.className = "help error";
      status.textContent = error.message;
    } finally {
      buttons.forEach(button => { button.disabled = false; });
    }
  }

  $("#model-test").onclick = () => submit(true);
  form.onsubmit = event => { event.preventDefault(); submit(false); };
  showKeyState();
}


const commands = ["Previous","PlayPause","Next","Stop"];
function send(command, callback) {
  chrome.runtime.sendNativeMessage("org.phosphordeck.controls", {command}, answer => {
    const error = chrome.runtime.lastError;
    if (callback) callback(error ? {error:"Install the PhosphorDeck browser host."} : answer);
  });
}
if (typeof document === "undefined" || !document.querySelector("output")) {
  chrome.commands.onCommand.addListener(command => {
    if (commands.includes(command)) send(command);
  });
} else {
  const show = result => {
    document.querySelector("output").textContent = result.error || [result.state,result.title].filter(Boolean).join(" · ");
  };
  document.querySelectorAll("button").forEach(b => b.onclick = () => send(b.value,show));
  send("Status",show);
  setInterval(() => send("Status",show),2000);
}

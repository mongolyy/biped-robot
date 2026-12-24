const walkBtn = document.querySelector('#walk');
const stopBtn = document.querySelector('#stop');
const statusLine = document.querySelector('#state');
const mic = document.querySelector('#mic');
const feedback = document.querySelector('#feedback');
const phrase = document.querySelector('#phrase');
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let trial = 0;
let serial = 0;
let starting = false;
let walking = false;
let stopPending = false;
let recognition = null;

function endVoice(message) {
    const previous = recognition;
    recognition = null;
    mic.textContent = '音声入力をオン';
    mic.setAttribute('aria-pressed', 'false');
    if (message) feedback.textContent = message;
    if (previous) previous.abort();
}

async function send(action) {
    const id = ++serial;
    try {
        const res = await fetch(action + '/' + trial, {
            method: 'POST', headers: {'X-Demo': '1'}, signal: AbortSignal.timeout(1500)
        });
        if (!res.ok) throw Error();
        const data = await res.json();
        if (id !== serial) return;
        trial = data.trial;
        statusLine.textContent = data.state;
        walkBtn.disabled = !data.ready;
        const wasWalking = walking;
        walking = data.state === '歩行中';
        stopBtn.disabled = !walking;
        if (!walking) stopPending = false;
        if (wasWalking && !walking && recognition) {
            endVoice('歩行終了。音声入力をオフにしました。');
        }
    } catch {
        if (id !== serial) return;
        statusLine.textContent = '通信できません。PCを確認してください';
        walkBtn.disabled = true;
        if (recognition) endVoice('通信エラーで音声入力を終了しました。');
    }
}

async function walk() {
    if (walkBtn.disabled || starting) return;
    starting = true;
    walkBtn.disabled = true;
    stopBtn.disabled = false;
    try {
        await send('walk');
        // 開始応答を待つ間に届いた停止は、更新後の試行番号で送る。
        if (stopPending) {
            if (!walking) await send('status');
            if (walking) await send('stop');
        }
    } finally {
        starting = false;
    }
}

function stop() {
    if (recognition) endVoice('音声入力をオフにしました。');
    if (stopBtn.disabled) return;
    stopPending = true;
    if (!starting) send('stop');
}
walkBtn.onclick = walk;
stopBtn.onclick = stop;

function normalize(text) {
    return text.replace(/\s/g, '').replace(/[。！？.!?]+$/, '');
}
function isStop(text) {
    return ['止まって', 'とまって', '停まって'].includes(normalize(text));
}
function command(text) {
    const word = normalize(text);
    feedback.textContent = '入力「' + text + '」';
    if (isStop(text)) {
        stop();
        feedback.textContent = '入力「' + text + '」';
    } else if (['歩いて', 'あるいて'].includes(word)) {
        if (walkBtn.disabled) feedback.textContent += '　今は開始できません';
        else walk();
    } else {
        feedback.textContent += '　「歩いて」か「止まって」と話してください';
    }
}

document.querySelector('#dictation').onsubmit = event => {
    event.preventDefault();
    if (recognition) endVoice();
    command(phrase.value);
    phrase.value = '';
};

if (!window.isSecureContext || !Recognition) {
    mic.disabled = true;
    feedback.textContent = !window.isSecureContext
        ? 'マイクの利用には HTTPS が必要です。'
        : 'このブラウザは音声認識に対応していません。';
    document.querySelector('#fallback').open = true;
} else {
    mic.onclick = () => {
        if (recognition) return endVoice('音声入力をオフにしました。');
        try {
            const session = new Recognition();
            recognition = session;
            session.lang = 'ja-JP';
            session.continuous = true;
            session.interimResults = false;
            let processed = 0;
            session.onstart = () => {
                if (recognition === session) feedback.textContent = '聞き取り中…';
            };
            session.onresult = event => {
                if (recognition !== session || document.hidden) return;
                const words = [];
                for (let i = Math.max(processed, event.resultIndex); i < event.results.length; i++) {
                    if (!event.results[i].isFinal) break;
                    processed = i + 1;
                    words.push(event.results[i][0].transcript);
                }
                // 同じ通知に複数の発話が含まれる場合、開始より停止を優先する。
                if (words.length) command(words.find(isStop) ?? words.at(-1));
            };
            session.onerror = event => {
                if (recognition !== session) return;
                endVoice(event.error === 'not-allowed'
                    ? 'マイクの利用を許可してください。'
                    : '聞き取れませんでした。ボタンでも操作できます。');
            };
            session.onend = () => {
                if (recognition === session) endVoice('音声入力終了。再開は音声入力をオンにしてください。');
            };
            mic.textContent = '音声入力をオフ';
            mic.setAttribute('aria-pressed', 'true');
            feedback.textContent = 'マイクを起動中…';
            session.start();
        } catch {
            endVoice('マイクを起動できません。ボタンでも操作できます。');
        }
    };
}
document.addEventListener('visibilitychange', () => {
    if (document.hidden && recognition) endVoice('音声入力をオフにしました。');
});
async function poll() {
    if (!starting) await send(stopPending && walking ? 'stop' : 'status');
    setTimeout(poll, 400);
}
poll();

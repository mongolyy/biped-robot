// 実際に配信するスクリプトを、音声認識と画面を模擬して実行する。
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(0, 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));

async function page(secure = true, supported = true) {
    const ui = {};
    const commands = [];
    let session;
    let trial = 0;
    let state = '待機中';
    class Recognition {
        start() { session = this; this.onstart(); }
        abort() { this.onend(); }
    }
    const document = {
        querySelector: key => ui[key] ??= {setAttribute() {}},
        addEventListener(name, callback) { this[name] = callback; }
    };
    const window = {isSecureContext: secure, webkitSpeechRecognition: supported && Recognition};
    vm.runInNewContext(source, {
        document, window, AbortSignal, setTimeout() {},
        async fetch(path, options) {
            assert.equal(options.method, 'POST');
            assert.equal(options.body, undefined);
            const [action, id] = path.split('/');
            assert.equal(Number(id), trial);
            if (action !== 'status') commands.push(path);
            if (action === 'walk') { trial++; state = '歩行中'; }
            if (action === 'stop') state = '停止処理中';
            return {ok: true, json: async () => ({state, trial, ready: state === '待機中'})};
        }
    });
    await tick();
    return {ui, commands, document, start() { ui['#mic'].onclick(); return session; }};
}

function result(text, isFinal = true) {
    return {0: {transcript: text}, isFinal};
}

async function main() {
    const p = await page();
    const mic = p.start();
    assert.equal(mic.lang, 'ja-JP');
    const results = [result('歩いてください'), result('歩いて', false)];
    mic.onresult({resultIndex: 0, results});
    assert.deepEqual(p.commands, []);
    results[1] = result('歩いて。');
    mic.onresult({resultIndex: 1, results});
    await tick();
    results.push(result('止まって！'));
    mic.onresult({resultIndex: 2, results});
    await tick();
    assert.deepEqual(p.commands, ['walk/0', 'stop/1']);

    const quick = await page();
    const fast = quick.start();
    fast.onresult({resultIndex: 0, results: [result('あるいて')]});
    fast.onresult({resultIndex: 1, results: [result('あるいて'), result('とまって')]});
    await tick();
    assert.deepEqual(quick.commands, ['walk/0', 'stop/1']);

    const blocked = await page();
    const denied = blocked.start();
    denied.onerror({error: 'not-allowed'});
    denied.onresult({resultIndex: 0, results: [result('歩いて')]});
    assert.match(blocked.ui['#feedback'].textContent, /許可/);
    assert.deepEqual(blocked.commands, []);
    const again = blocked.start();
    again.onresult({resultIndex: 0, results: [result('止まって'), result('歩いて')]});
    assert.deepEqual(blocked.commands, []);

    for (const fallback of [await page(false), await page(true, false)]) {
        assert.equal(fallback.ui['#mic'].disabled, true);
        assert.equal(fallback.ui['#fallback'].open, true);
        fallback.ui['#phrase'].value = '歩いて';
        fallback.ui['#dictation'].onsubmit({preventDefault() {}});
        await tick();
        fallback.ui['#stop'].onclick();
        await tick();
        assert.deepEqual(fallback.commands, ['walk/0', 'stop/1']);
    }
}
main().catch(error => { console.error(error); process.exitCode = 1; });

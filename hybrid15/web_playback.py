"""Install progressive playback in the served page without changing the user's HTML or CMD."""
_PARSE = 'append(typeof chunk === "string"?chunk:chunk.answer ?? chunk.text);'
_END = 'if (!req.text.trim()) throw new Error("Empty reply");'
_START = 'async function sendMessage('


def install(page):
    if not all(page.count(key) == 1 for key in (_START, _PARSE, _END)):
        return page
    page = page.replace(_START, _PLAYER + "\n" + _START)
    page = page.replace(_PARSE, '''
                if (chunk.progressive && typeof unlockGeorge === "function")
                    acceptSentence(req, chunk);
                else ''' + _PARSE)
    return page.replace(_END, '''
        if(req.progressive) {
            if(!req.complete || !req.text.trim()) throw Error("Incomplete stream");
            if(req.player) req.player.done();
            const message={role:"assistant", text:req.text};
            chat.messages.push(message);
            chat.updatedAt=Date.now();
            saveHistory();
            toolsFor(view.row,message);
            if($("jump").hidden) scrollToEnd();
            return;
        }
        ''' + _END)


_PLAYER = r"""
function acceptSentence(req, packet) {
    if (active !== req || typeof packet.answer !== "string") return;
    if (!req.progressive) {
        req.progressive = true;
        if (voiceResponseEnabled && canSpeak()) req.player = sentencePlayer(req);
    }
    const offset = req.text.length;
    req.text += packet.answer;
    req.complete = !!packet.final;
    if (!req.player || req.player !== audio) updateText(req.view, req.text);
    else req.player.add(packet.answer, offset);
}

// One audio clock for the whole reply. Queue the next synthesis while the last clip plays.
function sentencePlayer(req) {
    stopReply();
    unlockGeorge();
    const ctx = georgeContext, panel = $("playback");
    const label = panel.querySelector("span:not(.audio-wave)");
    const control = new AbortController(), sources = new Set(), marks = [];
    let frame, index = 0, last = 0, next = 0, ended = false;
    let pending = Promise.resolve();
    const player = {
        add(part, offset) {
            // The remaining text, including the final source, is visible on completion.
            const spoken = part.split(/(?:^|\n)\s*(?:sources?|records consulted)\s*:/i)[0];
            if (!spoken.trim()) return;
            pending = pending.then(() => fetchAudio(spoken, offset)).catch(() => {
                if (audio !== player) return;
                player.stop();
                notify("George is unavailable. Showing the answer as text.");
            });
        },
        done() { pending.then(() => { ended = true; }); },
        stop() {
            if (audio !== player) return;
            audio = null;
            cancelAnimationFrame(frame);
            control.abort();
            for (const node of sources) {
                node.onended = null;
                try { node.stop(); node.disconnect(); } catch (_) {}
            }
            sources.clear();
            panel.hidden = true;
            updateText(req.view, req.text);
        }
    };
    function tick() {
        if (audio !== player) return;
        let now = ctx.currentTime - (ctx.outputLatency || 0);
        if (ctx.getOutputTimestamp) {
            const t = ctx.getOutputTimestamp();
            if (t.contextTime > 0 && t.performanceTime > 0 && ctx.state === "running")
                now = Math.min(ctx.currentTime,t.contextTime+(performance.now()-t.performanceTime)/1000);
        }
        let end = last;
        while (index < marks.length && marks[index][0] <= now) end = marks[index++][1];
        if (end > last) {
            last = end;
            const visible = req.text.slice(0, end);
            updateText(req.view, visible);
            const part = visible.match(/\S+\s*$/u);
            if (part) {
                const word = document.createElement("span");
                word.className = "george-now";
                word.textContent = part[0];
                req.view.bubble.replaceChildren(document.createTextNode(visible.slice(0,part.index)),word);
            }
        }
        if (ended && !sources.size && now >= next) return player.stop();
        frame = requestAnimationFrame(tick);
    }
    function schedule(packet, offset) {
        const pcm = atob(packet.audio);
        const buf = ctx.createBuffer(1, pcm.length/2, 24000);
        const samples = buf.getChannelData(0);
        for (let i=0; i<samples.length; i++) {
            const v = pcm.charCodeAt(2*i) | pcm.charCodeAt(2*i+1)<<8;
            samples[i] = (v>=32768 ? v-65536 : v)/32768;
        }
        const node = ctx.createBufferSource();
        node.buffer = buf;
        node.playbackRate.value = rate;
        const speed = node.playbackRate.value;
        node.connect(ctx.destination);
        node.onended = () => { sources.delete(node); node.disconnect(); };
        sources.add(node);
        const start = Math.max(next, ctx.currentTime+0.035);
        for (const [time,end] of packet.marks) marks.push([start+time/speed,offset+end]);
        node.start(start);
        next = start + buf.duration/speed;
        if (label) label.textContent = "George speaking";
    }
    async function fetchAudio(text, offset) {
        if (audio !== player) return;
        if (!ctx) throw Error("No audio context");
        if (ctx.state !== "running") await Promise.race([ctx.resume(), new Promise((_,reject) =>
            setTimeout(() => reject(Error("Audio is paused")), 3000))]);
        if (audio !== player) return;
        const response = await fetch("/aitam/george", {
            method:"POST", signal:control.signal, cache:"no-store",
            headers:{"Content-Type":"application/json","X-AITAM-Voice":"George"},
            body:JSON.stringify({text})
        });
        if (!response.ok) throw Error("Voice request failed");
        const reader = response.body.getReader(), decoder = new TextDecoder();
        let partial="";
        while (audio === player) {
            const piece = await reader.read();
            if (audio !== player) return;
            if (piece.done) throw Error("Incomplete audio");
            partial += decoder.decode(piece.value,{stream:true});
            const lines = partial.split("\n");
            partial = lines.pop();
            for (const line of lines) {
                if (!line.trim()) continue;
                const packet = JSON.parse(line);
                if (packet.error) throw Error("Synthesis failed");
                if (packet.done) return;
                schedule(packet, offset);
            }
        }
    }
    panel.hidden=false;
    if (label) label.textContent="Loading George…";
    audio=player;
    if (ctx) frame=requestAnimationFrame(tick);
    return player;
}
"""

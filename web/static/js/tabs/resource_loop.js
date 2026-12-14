// 8环节闭环总控台 —— 全部动作走 8899 /api，结果实时回显可微调

const RL_CHAIN = [
    { n: '①', label: '资源影像/信息' },
    { n: '②', label: '生成视频' },
    { n: '③', label: '发布视频' },
    { n: '④', label: '链接/ID回写' },
    { n: '⑤', label: '视频反查资源' },
    { n: '⑥', label: '缺口采集' },
    { n: '⑦', label: '业主确认回写' },
    { n: '⑧', label: '需求匹配/收集' },
];

function rlRenderChain(activeIdx) {
    const bar = document.getElementById('rlChainBar');
    if (!bar) return;
    safeSetHTML(bar, RL_CHAIN.map((s, i) => {
        const done = i <= activeIdx
        const bg = done ? 'rgba(34,197,94,0.18)' : 'rgba(255,255,255,0.04)'
        const col = done ? '#4ade80' : 'var(--dim)'
        const border = done ? '1px solid rgba(34,197,94,0.4)' : '1px solid rgba(255,255,255,0.08)'
        return `<div style="padding:7px 12px; border-radius:8px; background:${bg}; color:${col}; border:${border}; font-size:12px; font-weight:600">${s.n} ${s.label}</div>`
    }).join(''));
}

function rlBox(id, color, title, body) {
    safeSetHTML(document.getElementById(id), `
        <div style="border-left:3px solid ${color}; padding:10px 12px; background:rgba(0,0,0,0.2); border-radius:6px">
            <div style="font-size:12px; font-weight:700; color:${color}; margin-bottom:6px">${title}</div>
            <div style="font-size:12px; color:#e2e8f0; white-space:pre-wrap; line-height:1.6">${body}</div>
        </div>`);
}

/* ==================================================================
   ☀️ SOLAR FLYWHEEL —— 太阳系飞轮引擎（真实能量驱动）
   ================================================================== */
const FW = {
    canvas: null, ctx: null, raf: 0, running: false,
    w: 0, h: 0, dpr: 1, cx: 0, cy: 0,
    tilt: 0.42,               // 轨道面倾角（俯视太阳系）
    R: 0,                     // 最外轨道基准
    energy: 0, targetEnergy: 0,
    speed: 0.12,
    stages: [], metrics: {},
    asteroids: [], stars: [], nebula: [], comets: [],
    mouse: { x: -1, y: -1, node: null },
    lastFetch: 0, lastSpawn: 0,
    nodeScreen: [],
    pulse: 0,
};

// 8 环节 → 8 颗行星（类比真实太阳系的配色/体积/卫星）
const PLANETS = [
    { name:'水星', glyph:'📥', base:0.155, size:6.5, col:'#b9a98f', glow:'rgba(200,180,150,', moons:0, ring:false },
    { name:'金星', glyph:'🎬', base:0.225, size:10,  col:'#e8c27a', glow:'rgba(240,200,120,', moons:0, ring:false },
    { name:'地球', glyph:'📡', base:0.31,  size:10.5,col:'#5aa9f0', glow:'rgba(110,180,255,', moons:1, ring:false },
    { name:'火星', glyph:'🔗', base:0.395, size:8.5, col:'#e07a52', glow:'rgba(235,130,90,', moons:2, ring:false },
    { name:'木星', glyph:'🔍', base:0.52,  size:20,  col:'#e0b88a', glow:'rgba(230,195,140,', moons:4, ring:false, bands:true },
    { name:'土星', glyph:'🕳️', base:0.66,  size:17.5,col:'#e6cf94', glow:'rgba(235,210,150,', moons:3, ring:true },
    { name:'天王星', glyph:'💬', base:0.80, size:13,  col:'#8fd8d6', glow:'rgba(150,225,225,', moons:2, ring:true },
    { name:'海王星', glyph:'🎯', base:0.94,  size:12.5,col:'#6a8df0', glow:'rgba(120,150,255,', moons:1, ring:false, bands:true },
];

function fwInit() {
    const canvas = document.getElementById('fwCanvas');
    if (!canvas) return;
    const sameCanvas = FW.canvas === canvas;
    // 同一个 canvas 且在跑：仅自适应，不重复启动
    if (FW.running && sameCanvas) { fwResize(); return; }
    // canvas 是新节点（页签HTML被重新注入）：旧循环画在已失效的旧canvas上，必须彻底重启
    if (FW.running && !sameCanvas) {
        cancelAnimationFrame(FW.raf);
        FW.running = false;
        FW.mouse.node = null;
    }
    FW.canvas = canvas;
    FW.ctx = canvas.getContext('2d');
    fwResize();
    if (!FW._winHooked) { window.addEventListener('resize', fwResize); FW._winHooked = true; }
    FW.canvas.addEventListener('mousemove', fwOnMove);
    FW.canvas.addEventListener('mouseleave', () => { FW.mouse.node = null; fwHideTip(); });
    FW.running = true;
    fwBuildStars();
    // 首屏立即拉取真实数据（不等 6 秒轮询门），避免开场长时间显示 0
    FW.lastFetch = performance.now();
    fwFetchData(FW.lastFetch, true);
    fwFrame._last = 0;
    const t0 = performance.now();
    FW.raf = requestAnimationFrame((t) => fwFrame(t, t0));
}

function fwResize() {
    const stage = document.getElementById('fwStage');
    if (!stage || !FW.canvas) return;
    const rect = stage.getBoundingClientRect();
    FW.dpr = Math.min(window.devicePixelRatio || 1, 2);
    FW.w = rect.width; FW.h = rect.height;
    FW.canvas.width = FW.w * FW.dpr;
    FW.canvas.height = FW.h * FW.dpr;
    FW.ctx.setTransform(FW.dpr, 0, 0, FW.dpr, 0, 0);
    FW.cx = FW.w / 2;
    FW.cy = FW.h * 0.42;
    FW.R = Math.min(FW.w, FW.h) * 0.42;
    FW.cy = FW.h * 0.50;
    if (!FW.planetAngles) {
        FW.planetAngles = PLANETS.map(() => Math.random() * Math.PI * 2);
        FW.moonAngles = PLANETS.map(p => Array.from({ length: p.moons }, () => Math.random() * Math.PI * 2));
    }
}

function fwBuildStars() {
    FW.stars = [];
    for (let i = 0; i < 320; i++) {
        FW.stars.push({
            x: Math.random(), y: Math.random(),
            r: Math.random() * 1.4 + 0.2,
            a: Math.random() * 0.7 + 0.15,
            tw: Math.random() * 2.2 + 0.4,
        });
    }
    // 大颗亮星
    for (let i = 0; i < 14; i++) {
        FW.stars.push({ x: Math.random(), y: Math.random(), r: Math.random()*1.2+1.4, a: 0.8, tw: 1.2, bright:true });
    }
    // 星云团（离屏软光斑）
    FW.nebula = [];
    const nebCols = [[260,0.5],[200,0.5],[320,0.45],[175,0.5]];
    for (let i=0;i<5;i++){
        const c = nebCols[i % nebCols.length];
        FW.nebula.push({
            x: 0.15 + Math.random()*0.7, y: 0.1 + Math.random()*0.8,
            r: 180 + Math.random()*260, hue: c[0], a: 0.05 + Math.random()*0.06,
        });
    }
}

function fwDrawNebula(ctx) {
    for (const n of FW.nebula) {
        const g = ctx.createRadialGradient(n.x*FW.w, n.y*FW.h, 0, n.x*FW.w, n.y*FW.h, n.r);
        g.addColorStop(0, `hsla(${n.hue},80%,65%,${n.a})`);
        g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = g;
        ctx.fillRect(0,0,FW.w,FW.h);
    }
}

// —— 3D 投影 ——
function fwProject(theta, radius) {
    const x = Math.cos(theta) * radius;
    const z = Math.sin(theta) * radius;
    const sinT = Math.sin(FW.tilt), cosT = Math.cos(FW.tilt);
    const yp = -z * sinT;
    const zp = z * cosT;
    const persp = 720 / (720 + zp);
    return {
        x: FW.cx + x * persp,
        y: FW.cy + yp * persp,
        z: zp, s: persp,
    };
}

async function fwFetchData(now, immediate) {
    FW.lastFetch = now;
    let d;
    try { d = await api('client_conversion_flywheel', {}); }
    catch (e) { return; }
    if (!d || !d.success) return;
    FW.stages = d.stages || [];
    FW.metrics = d.metrics || {};
    FW.targetEnergy = d.energy || 0;
    // 首屏/重新打开：能量直接落位到真实值，避免从 0 缓慢爬升造成"假0"
    if (immediate) FW.energy = FW.targetEnergy;
    const m = d.metrics || {};
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    set('fwMRes', m.resources || 0);
    set('fwMLedger', m.ledger || 0);
    set('fwMPub', m.published || 0);
    set('fwMPending', m.pending_owner || 0);
}

function fwOnMove(e) {
    const rect = FW.canvas.getBoundingClientRect();
    FW.mouse.x = e.clientX - rect.left;
    FW.mouse.y = e.clientY - rect.top;
}

function fwShowTip(node, x, y) {
    const tip = document.getElementById('fwNodeTip');
    const active = node.state === 'active';
    safeSetHTML(tip, `
        <div style="font-size:13px; font-weight:800; color:${active ? '#7dd3fc' : '#8aa0c4'}">${node.glyph} ${node.label}</div>
        <div style="font-size:11px; color:#aac4ee; margin-top:5px">实时负载：<b style="color:#fff">${node.count}</b></div>
        <div style="font-size:11px; margin-top:3px; color:${active ? '#5eead4' : '#7d8bab'}">${active ? '● 运行中' : '○ 待蓄能'}</div>`);
    tip.style.display = 'block';
    const sx = Math.min(x + 14, FW.w - 210);
    const sy = Math.min(y + 14, FW.h - 90);
    tip.style.left = sx + 'px';
    tip.style.top = sy + 'px';
}
function fwHideTip() { document.getElementById('fwNodeTip').style.display = 'none'; }

// —— 吞噬小行星（资源/消息被螺旋吸入太阳） ——
function fwSpawnParticle() {
    const a0 = Math.random() * Math.PI * 2;
    FW.asteroids.push({
        a: a0,
        r: FW.R * (0.85 + Math.random() * 0.25),
        life: 0,
        ttl: 3.2 + Math.random() * 2.4,
        hue: Math.random() < 0.55 ? 35 : Math.random() < 0.75 ? 200 : 270,
        spin: 0.5 + Math.random() * 0.8,
    });
}

function fwFrame(now, t0) {
    if (!FW.running) return;
    try {
    const dt = Math.min((now - (fwFrame._last || now)) / 1000, 0.05);
    fwFrame._last = now;

    // 数据拉取（每 6 秒）
    if (now - FW.lastFetch > 6000) fwFetchData(now);

    // 能量平滑 + 公转速度：资源/能量越多公转越快（仍庄重）
    FW.energy += (FW.targetEnergy - FW.energy) * Math.min(dt * 1.2, 1);
    const targetSpeed = 0.05 + Math.min(FW.energy / 3000, 0.85);
    FW.speed += (targetSpeed - FW.speed) * Math.min(dt * 1.5, 1);
    FW.pulse += dt * 2.4;

    const ctx = FW.ctx;
    ctx.clearRect(0, 0, FW.w, FW.h);

    fwDrawNebula(ctx);
    fwDrawStars(ctx, now / 1000);
    fwDrawOrbits(ctx);
    fwDrawComets(ctx, dt);
    fwUpdateDrawAsteroids(ctx, dt);
    fwDrawSun(ctx);
    fwDrawPlanets(ctx, dt);

    // 悬停检测
    let hovered = null;
    for (const n of FW.nodeScreen) {
        const dx = FW.mouse.x - n.p.x, dy = FW.mouse.y - n.p.y;
        if (dx * dx + dy * dy < (n.rad + 8) * (n.rad + 8)) { hovered = n; break; }
    }
    if (hovered && hovered !== FW.mouse.node) { FW.mouse.node = hovered; fwShowTip(hovered, hovered.p.x, hovered.p.y); }
    else if (!hovered && FW.mouse.node) { FW.mouse.node = null; fwHideTip(); }
    else if (hovered) { const tip = document.getElementById('fwNodeTip'); tip.style.left = Math.min(hovered.p.x + 14, FW.w - 210) + 'px'; tip.style.top = Math.min(hovered.p.y + 14, FW.h - 90) + 'px'; }

    // HUD
    const eEl = document.getElementById('fwEnergy');
    const sEl = document.getElementById('fwSpeed');
    const stEl = document.getElementById('fwStatus');
    if (eEl) eEl.textContent = Math.round(FW.energy).toLocaleString();
    if (sEl) sEl.textContent = (FW.speed * 10).toFixed(1);
    if (stEl) {
        const nAct = FW.stages.filter(s => s.state === 'active').length;
        stEl.textContent = FW.energy > 600 ? `${nAct}/8 环节运转 · 飞轮加速中` :
                            FW.energy > 0 ? `${nAct}/8 环节运转 · 吞噬蓄能` : '飞轮蓄能中…';
    }
    } catch (fwErr) {
        // 单帧绘制异常绝不能让飞轮永久停转；记录后下一帧继续
        try { console.warn('[Flywheel frame error]', fwErr); } catch (_) {}
    } finally {
        if (FW.running) FW.raf = requestAnimationFrame((t) => fwFrame(t, t0));
    }
}

function fwDrawStars(ctx, tsec) {
    for (const st of FW.stars) {
        const tw = 0.5 + 0.5 * Math.sin(tsec * st.tw);
        ctx.globalAlpha = st.a * (0.5 + tw * 0.5);
        ctx.fillStyle = '#bcd6ff';
        ctx.beginPath();
        ctx.arc(st.x * FW.w, st.y * FW.h, st.r, 0, Math.PI * 2);
        ctx.fill();
    }
    ctx.globalAlpha = 1;
}

function fwDrawOrbits(ctx) {
    ctx.lineCap = 'round';
    PLANETS.forEach((pl, i) => {
        const r = FW.R * pl.base;
        const segs = 128;
        const active = (FW.stages[i] || {}).state === 'active';
        ctx.beginPath();
        for (let s = 0; s <= segs; s++) {
            const a = (s / segs) * Math.PI * 2;
            const p = fwProject(a, r);
            if (s === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
        }
        ctx.strokeStyle = active ? 'rgba(140,195,255,0.30)' : 'rgba(120,150,200,0.13)';
        ctx.lineWidth = active ? 1.2 : 0.8;
        ctx.stroke();
    });
    ctx.lineCap = 'butt';
}

function fwDrawSun(ctx) {
    const breathe = 1 + 0.06 * Math.sin(FW.pulse);
    const sunR = FW.R * 0.072 * breathe * (1 + Math.min(FW.energy / 2200, 0.5));

    // 外层日冕（多层光晕）
    const corona = ctx.createRadialGradient(FW.cx, FW.cy, sunR*0.4, FW.cx, FW.cy, sunR*6);
    corona.addColorStop(0, 'rgba(255,236,180,0.75)');
    corona.addColorStop(0.25, 'rgba(255,190,90,0.40)');
    corona.addColorStop(0.55, 'rgba(255,140,50,0.14)');
    corona.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = corona;
    ctx.beginPath(); ctx.arc(FW.cx, FW.cy, sunR*6, 0, Math.PI*2); ctx.fill();

    // 太阳本体（炽热橙黄渐变）
    const body = ctx.createRadialGradient(FW.cx - sunR*0.3, FW.cy - sunR*0.3, sunR*0.1, FW.cx, FW.cy, sunR);
    body.addColorStop(0, '#fffbe8');
    body.addColorStop(0.45, '#ffd66b');
    body.addColorStop(0.8, '#ff9d3c');
    body.addColorStop(1, '#f26a21');
    ctx.fillStyle = body;
    ctx.beginPath(); ctx.arc(FW.cx, FW.cy, sunR, 0, Math.PI*2); ctx.fill();

    // 日珥（沿边缘跳动的小火焰）
    ctx.strokeStyle = 'rgba(255,200,110,0.55)';
    ctx.lineWidth = 1.4;
    for (let i=0;i<12;i++){
        const a = (i/12)*Math.PI*2 + FW.pulse*0.15;
        const r1 = sunR, r2 = sunR*(1.12+0.1*Math.sin(FW.pulse+i));
        ctx.beginPath();
        ctx.moveTo(FW.cx+Math.cos(a)*r1, FW.cy+Math.sin(a)*r1);
        ctx.lineTo(FW.cx+Math.cos(a)*r2, FW.cy+Math.sin(a)*r2);
        ctx.stroke();
    }

    // 中心能量数字
    ctx.fillStyle = '#7c2d12';
    ctx.font = `700 ${Math.max(11,sunR*0.85)}px -apple-system, sans-serif`;
    ctx.textAlign = 'center';
    ctx.fillText(Math.round(FW.energy).toLocaleString(), FW.cx, FW.cy+sunR*0.3);
}

// —— 彗星：偶发斜穿太阳系，拖长尾巴 ——
function fwDrawComets(ctx, dt) {
    if (!FW._comets) FW._comets = [];
    FW._cometTimer = (FW._cometTimer || 2) - dt;
    if (FW._cometTimer <= 0 && FW._comets.length < 1) {
        FW._cometTimer = 9 + Math.random()*12;
        FW._comets.push({ x:-0.15, y:Math.random()*0.5+0.1, vx:0.35+Math.random()*0.2, vy:0.18, trail:[] });
    }
    const alive=[];
    for (const c of FW._comets) {
        c.x += c.vx*dt; c.y += c.vy*dt;
        c.trail.push({x:c.x,y:c.y});
        if (c.trail.length>24) c.trail.shift();
        if (c.x<1.2) alive.push(c);
    }
    for (const c of alive) {
        for (let i=0;i<c.trail.length;i++){
            const t=c.trail[i], k=i/c.trail.length;
            ctx.fillStyle=`rgba(180,225,255,${k*0.5})`;
            ctx.beginPath(); ctx.arc(t.x*FW.w,t.y*FW.h,k*2.2,0,Math.PI*2); ctx.fill();
        }
        ctx.fillStyle='#eaf6ff';
        ctx.shadowColor='#bcd6ff'; ctx.shadowBlur=10;
        ctx.beginPath(); ctx.arc(c.x*FW.w,c.y*FW.h,2.6,0,Math.PI*2); ctx.fill();
        ctx.shadowBlur=0;
    }
    FW._comets=alive;
}

function fwUpdateDrawAsteroids(ctx, dt) {
    const spawnRate = 1.6 + FW.energy / 320;
    FW.lastSpawn += dt;
    if (FW.lastSpawn > 1 / spawnRate) {
        FW.lastSpawn = 0;
        fwSpawnParticle();
    }
    const alive = [];
    for (const pt of FW.asteroids) {
        pt.life += dt;
        const k = pt.life / pt.ttl;
        if (k >= 1) { FW._flash = (FW._flash || 0) + 0.5; continue; }
        pt.a += pt.spin * dt * (1 + k * 2.5);
        pt.r = FW.R * (1.02 * (1 - k) + 0.02);
        const p = fwProject(pt.a, pt.r);
        pt._p = p; pt._k = k;
        alive.push(pt);
    }
    alive.sort((a, b) => b._p.z - a._p.z);
    for (const pt of alive) {
        const p = pt._p;
        const alpha = (1 - pt._k * 0.6);
        ctx.fillStyle = `hsla(${pt.hue},70%,72%,${alpha})`;
        ctx.shadowColor = `hsla(${pt.hue},80%,65%,0.9)`;
        ctx.shadowBlur = 7;
        const sz = 2.4 * p.s;
        ctx.beginPath();
        for (let v=0;v<5;v++){
            const aa=(v/5)*Math.PI*2, rr=sz*(0.7+0.5*((v*7)%3)/3);
            const xx=p.x+Math.cos(aa)*rr, yy=p.y+Math.sin(aa)*rr;
            if(v===0)ctx.moveTo(xx,yy);else ctx.lineTo(xx,yy);
        }
        ctx.closePath(); ctx.fill();
        ctx.shadowBlur = 0;
    }
    FW.asteroids = alive;

    if (FW._flash > 0) {
        const fr = FW.R * 0.10 * (1 + FW._flash);
        const g = ctx.createRadialGradient(FW.cx, FW.cy, 0, FW.cx, FW.cy, fr);
        g.addColorStop(0, `rgba(255,220,150,${0.5*FW._flash})`);
        g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(FW.cx, FW.cy, fr, 0, Math.PI * 2); ctx.fill();
        FW._flash *= 0.82;
        if (FW._flash < 0.02) FW._flash = 0;
    }
}

function fwDrawPlanets(ctx, dt) {
    const fallback = ['资源入库','生成视频','发布视频','链接回写','反查资源','缺口采集','业主回写','需求匹配'];
    const list = [];
    for (let i = 0; i < 8; i++) {
        const def = PLANETS[i];
        const data = FW.stages[i] || { label: fallback[i], count: 0, state: 'idle' };
        // 开普勒第三定律近似：内圈快、外圈慢
        const orbital = FW.speed / Math.sqrt(def.base) * 0.42;
        FW.planetAngles[i] += orbital * dt;
        const a = FW.planetAngles[i];
        const r = FW.R * def.base;
        const p = fwProject(a, r);
        const active = data.state === 'active';
        // 行星半径：以 R/420 为缩放基准，真实负载略微放大
        const pr = def.size * (FW.R/420) * p.s * (1 + Math.min(data.count,10)*0.03);
        list.push({ p, pr, def, data, active, z: p.z, idx: i });
    }
    // 远→近绘制
    list.sort((a,b) => b.z - a.z);
    FW.nodeScreen = [];
    ctx.textAlign = 'center';

    for (const item of list) {
        const { p, pr, def, data, active } = item;

        // 行星光晕
        const glow = ctx.createRadialGradient(p.x,p.y,0,p.x,p.y,pr*3);
        glow.addColorStop(0, def.glow + (active?'0.7)':'0.35)'));
        glow.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = glow;
        ctx.beginPath(); ctx.arc(p.x,p.y,pr*3,0,Math.PI*2); ctx.fill();

        // 土星/天王星光环（在行星下方）
        if (def.ring) {
            ctx.save();
            ctx.translate(p.x,p.y);
            ctx.rotate(-0.4);
            ctx.scale(1, 0.34);
            ctx.strokeStyle = def.glow + '0.6)';
            ctx.lineWidth = Math.max(1.6, pr*0.28);
            ctx.beginPath(); ctx.arc(0,0,pr*1.75,0,Math.PI*2); ctx.stroke();
            ctx.strokeStyle = def.glow + '0.3)';
            ctx.lineWidth = Math.max(1, pr*0.14);
            ctx.beginPath(); ctx.arc(0,0,pr*2.15,0,Math.PI*2); ctx.stroke();
            ctx.restore();
        }

        // 行星本体
        const bg = ctx.createRadialGradient(p.x-pr*0.35,p.y-pr*0.35,pr*0.1,p.x,p.y,pr);
        bg.addColorStop(0, def.col);
        bg.addColorStop(1, '#0a1020');
        ctx.fillStyle = bg;
        ctx.beginPath(); ctx.arc(p.x,p.y,pr,0,Math.PI*2); ctx.fill();

        // 木星/海王星条纹
        if (def.bands) {
            ctx.save();
            ctx.beginPath(); ctx.arc(p.x,p.y,pr,0,Math.PI*2); ctx.clip();
            ctx.strokeStyle = 'rgba(255,255,255,0.18)';
            ctx.lineWidth = Math.max(1,pr*0.16);
            for (let b=-2;b<=2;b++){
                ctx.beginPath();
                ctx.moveTo(p.x-pr,p.y+b*pr*0.32);
                ctx.lineTo(p.x+pr,p.y+b*pr*0.32);
                ctx.stroke();
            }
            ctx.restore();
        }

        // 卫星
        const moonA = FW.moonAngles[item.idx];
        for (let m=0;m<def.moons;m++){
            moonA[m] += dt * (1.6 - m*0.3) / Math.sqrt(def.base) * 0.5;
            const md = pr*1.9;
            const mx = p.x + Math.cos(moonA[m])*md;
            const my = p.y + Math.sin(moonA[m])*md*0.45;
            ctx.fillStyle = '#d8e4f5';
            ctx.beginPath(); ctx.arc(mx,my,Math.max(1.1,pr*0.16),0,Math.PI*2); ctx.fill();
        }

        // 计数 + 名称（近侧显示中文环节名）
        ctx.fillStyle = active ? '#eaf6ff' : '#93a4c6';
        ctx.font = '700 10px -apple-system, sans-serif';
        ctx.fillText(data.count, p.x, p.y - pr - 6);
        if (p.z < 60) {
            ctx.fillStyle = active ? '#bfe3ff' : '#7484a8';
            ctx.font = '600 10px -apple-system, sans-serif';
            ctx.fillText(`${def.name}·${data.label}`, p.x, p.y + pr + 15);
        }

        FW.nodeScreen.push({ p, rad: pr, label: `${def.name}·${data.label}`, state: data.state, count: data.count, glyph: def.glyph });
    }
}


async function rlFindResource() {
    const key = document.getElementById('rlInputVideoKey').value.trim();
    if (!key) { showToast('请先粘贴视频链接/ID/标题', 'error'); return; }
    rlRenderChain(3);
    const res = await api('client_conversion_find_resource', { video_key: key });
    if (res.success && res.profile) {
        rlRenderChain(4);
        const p = res.profile;
        const fields = p.resource_fields || {};
        const fieldRows = Object.entries(fields)
            .map(([k, v]) => `<tr><td style="padding:3px 8px; color:var(--dim); white-space:nowrap">${escapeHtml(k)}</td><td style="padding:3px 8px">${escapeHtml(String(v))}</td></tr>`)
            .join('');
        safeSetHTML(document.getElementById('rlFoundResource'), `
            <div style="border-left:3px solid #38bdf8; padding:10px 12px; background:rgba(0,0,0,0.2); border-radius:6px">
                <div style="font-size:12px; font-weight:700; color:#38bdf8; margin-bottom:6px">✅ 命中资源档案：${escapeHtml(fields['资源标题'] || p.title || '')}</div>
                <table style="font-size:12px; border-collapse:collapse; width:100%">${fieldRows}</table>
            </div>`);
        document.getElementById('rlGapResourceId').value = p.id;
        document.getElementById('rlWbResourceId').value = p.id;
    } else {
        rlBox('rlFoundResource', '#f87171', '❌ 未命中', res.error || '未找到匹配的资源档案');
    }
}

async function rlAnalyzeGap() {
    const resourceId = document.getElementById('rlGapResourceId').value.trim();
    const query = document.getElementById('rlGapQuery').value.trim();
    if (!resourceId || !query) { showToast('请填入资源ID和客户问题', 'error'); return; }
    const res = await api('client_conversion_analyze_gap', { resource_id: resourceId, customer_query: query });
    if (res.success !== false && !res.error) {
        rlRenderChain(5);
        const gaps = (res.missing_info || []).map(g => `• ${g}`).join('\n');
        const body = `能否直接解答：${res.can_answer ? '是' : '否'}\n\n缺漏信息：\n${gaps || '无'}\n\n建议话术：\n${res.suggested_reply || ''}`;
        rlBox('rlGapResult', '#f59e0b', '📋 缺口分析完成（缺口已写入档案）', escapeHtml(body));
    } else {
        rlBox('rlGapResult', '#f87171', '❌ 分析失败', escapeHtml(res.error || ''));
    }
}

async function rlWriteback() {
    const resourceId = document.getElementById('rlWbResourceId').value.trim();
    const reply = document.getElementById('rlWbOwnerReply').value.trim();
    if (!resourceId || !reply) { showToast('请填入资源ID和业主回复', 'error'); return; }
    const res = await api('client_conversion_writeback_owner', { resource_id: resourceId, owner_reply: reply });
    if (res.success) {
        rlRenderChain(6);
        const rows = Object.entries(res.updated_fields || {})
            .map(([k, v]) => `• ${k}：${v}`).join('\n');
        rlBox('rlWbResult', '#4ade80', '✅ 业主信息已解析并回写档案', escapeHtml(rows));
    } else {
        rlBox('rlWbResult', '#f87171', '❌ 回写失败', escapeHtml(res.error || ''));
    }
}

async function rlMatchDemand() {
    const demand = document.getElementById('rlDemand').value.trim();
    const saveLedger = document.getElementById('rlSaveLedger').checked;
    if (!demand) { showToast('请先输入客户需求', 'error'); return; }
    const res = await api('client_conversion_match_demand', { customer_demand: demand, save_ledger: saveLedger });
    if (res.success !== false && !res.error) {
        rlRenderChain(7);
        const mr = (res.matched_resources || []).map(m => `• [${m.id}] ${m.reason}`).join('\n');
        const mc = (res.matched_customers || []).map(m => `• [${m.id}] ${m.reason}`).join('\n');
        const ledgerLine = saveLedger ? `\n\n需求台账：${res.ledger_saved ? `已登记（${res.ledger_id}）` : '已存在相同需求，跳过'}` : '';
        const body = `匹配资源：\n${mr || '无'}\n\n匹配历史客户：\n${mc || '无'}\n\n跟进建议：\n${res.action_plan || ''}${ledgerLine}`;
        rlBox('rlDemandResult', '#a78bfa', '🎯 匹配完成', escapeHtml(body));
    } else {
        rlBox('rlDemandResult', '#f87171', '❌ 匹配失败', escapeHtml(res.error || ''));
    }
}

async function initResourceLoopTab() {
    rlRenderChain(-1);
    rlLoadEvents();
    rlStartAutoRefresh();
    fwInit();
}

window.initResourceLoopTab = initResourceLoopTab;

let rlRefreshTimer = null;
function rlStartAutoRefresh() {
    if (rlRefreshTimer) clearInterval(rlRefreshTimer);
    rlRefreshTimer = setInterval(async () => {
        if (document.getElementById('rlAutoRefresh') && document.getElementById('rlAutoRefresh').checked) {
            await rlLoadEvents(true);
        }
    }, 8000);
}

async function rlLoadEvents(silent) {
    let res;
    try {
        res = await api('client_conversion_list_events', { limit: 40 });
    } catch (e) { return; }
    const feed = document.getElementById('rlEventFeed');
    if (!feed) return;
    const events = res.events || [];
    if (!events.length) {
        safeSetHTML(feed, '<div style="padding:14px; text-align:center; color:var(--dim); font-size:12px">暂无自动处理记录 —— Bot 收到评论/私信后会自动出现在这里</div>');
        return;
    }
    safeSetHTML(feed, events.map(ev => {
        const matched = ev.stage === 'comment_matched'
        const color = matched ? '#38bdf8' : '#a78bfa'
        const icon = matched ? '🎯' : '🟣'
        const gaps = (ev.missing_info || []).map(g => `• ${g}`).join('\n')
        const mres = (ev.matched_resources || []).map(m => `• [${m.id}] ${m.reason}`).join('\n')
        const detailLines = [
            ev.resource_details ? `关联资源详情：\n${ev.resource_details}` : '',
            gaps ? `待业主核实：\n${gaps}` : '',
            mres ? `台账匹配：\n${mres}` : '',
            ev.suggested_reply ? `建议回复：${ev.suggested_reply}` : '',
            ev.action_plan ? `跟进建议：${ev.action_plan}` : '',
            ev.ledger_saved ? `需求已登记台账：${ev.ledger_id}` : '',
        ].filter(Boolean).join('\n')
        const rid = ev.resource_id || ''
        return `
        <div onclick='rlUseEvent(${JSON.stringify(JSON.stringify({rid, video_key: ev.video_key}))})'
            style="cursor:pointer; border-left:3px solid ${color}; padding:9px 12px; background:rgba(0,0,0,0.2); border-radius:6px">
            <div style="display:flex; justify-content:space-between; font-size:12px">
                <span style="font-weight:700; color:${color}">${icon} ${escapeHtml(ev.speaker)}：${escapeHtml(ev.message)}</span>
                <span style="color:var(--dim); white-space:nowrap; margin-left:8px">${escapeHtml(ev.ts.slice(5,16).replace('T',' '))}</span>
            </div>
            <div style="font-size:11px; color:#cbd5e1; white-space:pre-wrap; line-height:1.55; margin-top:5px">${escapeHtml(detailLines)}</div>
            <div style="font-size:11px; margin-top:5px"><span style="color:#fbbf24">【${escapeHtml(ev.status)}】</span><span style="color:var(--dim)"> · 点击载入下方微调</span></div>
        </div>`
    }).join(''));
}

function rlUseEvent(jsonStr) {
    const d = JSON.parse(jsonStr);
    if (d.rid) {
        document.getElementById('rlGapResourceId').value = d.rid;
        document.getElementById('rlWbResourceId').value = d.rid;
    }
    if (d.video_key) document.getElementById('rlInputVideoKey').value = d.video_key;
    document.getElementById('rlEventFeed').scrollIntoView({ behavior: 'smooth', block: 'start' });
    showToast('已载入，可在下方对应区块微调', 'success');
}


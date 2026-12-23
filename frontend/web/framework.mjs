/*! vue
The MIT License (MIT)

Copyright (c) 2018-present, Yuxi (Evan) You

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
*/
/*! pinia
The MIT License (MIT)

Copyright (c) 2019-present Eduardo San Martin Morote

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
/*! vue-router
The MIT License (MIT)

Copyright (c) 2019-present Eduardo San Martin Morote

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
// @__NO_SIDE_EFFECTS__
function qs(e) {
  const t = /* @__PURE__ */ Object.create(null);
  for (const n of e.split(",")) t[n] = 1;
  return (n) => n in t;
}
const fe = {}, Wt = [], ot = () => {
}, wo = () => !1, Xn = (e) => e.charCodeAt(0) === 111 && e.charCodeAt(1) === 110 && // uppercase letter
(e.charCodeAt(2) > 122 || e.charCodeAt(2) < 97), zs = (e) => e.startsWith("onUpdate:"), Ee = Object.assign, Js = (e, t) => {
  const n = e.indexOf(t);
  n > -1 && e.splice(n, 1);
}, nl = Object.prototype.hasOwnProperty, ce = (e, t) => nl.call(e, t), z = Array.isArray, qt = (e) => An(e) === "[object Map]", tn = (e) => An(e) === "[object Set]", mr = (e) => An(e) === "[object Date]", X = (e) => typeof e == "function", be = (e) => typeof e == "string", ze = (e) => typeof e == "symbol", de = (e) => e !== null && typeof e == "object", ko = (e) => (de(e) || X(e)) && X(e.then) && X(e.catch), Co = Object.prototype.toString, An = (e) => Co.call(e), sl = (e) => An(e).slice(8, -1), xo = (e) => An(e) === "[object Object]", Zn = (e) => be(e) && e !== "NaN" && e[0] !== "-" && "" + parseInt(e, 10) === e, un = /* @__PURE__ */ qs(
  // the leading comma is intentional so empty string "" is also included
  ",key,ref,ref_for,ref_key,onVnodeBeforeMount,onVnodeMounted,onVnodeBeforeUpdate,onVnodeUpdated,onVnodeBeforeUnmount,onVnodeUnmounted"
), es = (e) => {
  const t = /* @__PURE__ */ Object.create(null);
  return ((n) => t[n] || (t[n] = e(n)));
}, rl = /-\w/g, Ke = es(
  (e) => e.replace(rl, (t) => t.slice(1).toUpperCase())
), ol = /\B([A-Z])/g, Tt = es(
  (e) => e.replace(ol, "-$1").toLowerCase()
), ts = es((e) => e.charAt(0).toUpperCase() + e.slice(1)), ms = es(
  (e) => e ? `on${ts(e)}` : ""
), At = (e, t) => !Object.is(e, t), Mn = (e, ...t) => {
  for (let n = 0; n < e.length; n++)
    e[n](...t);
}, Eo = (e, t, n, s = !1) => {
  Object.defineProperty(e, t, {
    configurable: !0,
    enumerable: !1,
    writable: s,
    value: n
  });
}, ns = (e) => {
  const t = parseFloat(e);
  return isNaN(t) ? e : t;
};
let vr;
const ss = () => vr || (vr = typeof globalThis < "u" ? globalThis : typeof self < "u" ? self : typeof window < "u" ? window : typeof global < "u" ? global : {});
function rs(e) {
  if (z(e)) {
    const t = {};
    for (let n = 0; n < e.length; n++) {
      const s = e[n], r = be(s) ? cl(s) : rs(s);
      if (r)
        for (const o in r)
          t[o] = r[o];
    }
    return t;
  } else if (be(e) || de(e))
    return e;
}
const il = /;(?![^(]*\))/g, ll = /:([^]+)/, al = /\/\*[^]*?\*\//g;
function cl(e) {
  const t = {};
  return e.replace(al, "").split(il).forEach((n) => {
    if (n) {
      const s = n.split(ll);
      s.length > 1 && (t[s[0].trim()] = s[1].trim());
    }
  }), t;
}
function os(e) {
  let t = "";
  if (be(e))
    t = e;
  else if (z(e))
    for (let n = 0; n < e.length; n++) {
      const s = os(e[n]);
      s && (t += s + " ");
    }
  else if (de(e))
    for (const n in e)
      e[n] && (t += n + " ");
  return t.trim();
}
const ul = "itemscope,allowfullscreen,formnovalidate,ismap,nomodule,novalidate,readonly", fl = /* @__PURE__ */ qs(ul);
function So(e) {
  return !!e || e === "";
}
function dl(e, t) {
  if (e.length !== t.length) return !1;
  let n = !0;
  for (let s = 0; n && s < e.length; s++)
    n = Ft(e[s], t[s]);
  return n;
}
function Ft(e, t) {
  if (e === t) return !0;
  let n = mr(e), s = mr(t);
  if (n || s)
    return n && s ? e.getTime() === t.getTime() : !1;
  if (n = ze(e), s = ze(t), n || s)
    return e === t;
  if (n = z(e), s = z(t), n || s)
    return n && s ? dl(e, t) : !1;
  if (n = de(e), s = de(t), n || s) {
    if (!n || !s)
      return !1;
    const r = Object.keys(e).length, o = Object.keys(t).length;
    if (r !== o)
      return !1;
    for (const i in e) {
      const l = e.hasOwnProperty(i), c = t.hasOwnProperty(i);
      if (l && !c || !l && c || !Ft(e[i], t[i]))
        return !1;
    }
  }
  return String(e) === String(t);
}
function Ys(e, t) {
  return e.findIndex((n) => Ft(n, t));
}
const Ao = (e) => !!(e && e.__v_isRef === !0), A = (e) => be(e) ? e : e == null ? "" : z(e) || de(e) && (e.toString === Co || !X(e.toString)) ? Ao(e) ? A(e.value) : JSON.stringify(e, Ro, 2) : String(e), Ro = (e, t) => Ao(t) ? Ro(e, t.value) : qt(t) ? {
  [`Map(${t.size})`]: [...t.entries()].reduce(
    (n, [s, r], o) => (n[vs(s, o) + " =>"] = r, n),
    {}
  )
} : tn(t) ? {
  [`Set(${t.size})`]: [...t.values()].map((n) => vs(n))
} : ze(t) ? vs(t) : de(t) && !z(t) && !xo(t) ? String(t) : t, vs = (e, t = "") => {
  var n;
  return (
    // Symbol.description in es2019+ so we need to cast here to pass
    // the lib: es2016 check
    ze(e) ? `Symbol(${(n = e.description) != null ? n : t})` : e
  );
};
let Se;
class $o {
  constructor(t = !1) {
    this.detached = t, this._active = !0, this._on = 0, this.effects = [], this.cleanups = [], this._isPaused = !1, this.parent = Se, !t && Se && (this.index = (Se.scopes || (Se.scopes = [])).push(
      this
    ) - 1);
  }
  get active() {
    return this._active;
  }
  pause() {
    if (this._active) {
      this._isPaused = !0;
      let t, n;
      if (this.scopes)
        for (t = 0, n = this.scopes.length; t < n; t++)
          this.scopes[t].pause();
      for (t = 0, n = this.effects.length; t < n; t++)
        this.effects[t].pause();
    }
  }
  /**
   * Resumes the effect scope, including all child scopes and effects.
   */
  resume() {
    if (this._active && this._isPaused) {
      this._isPaused = !1;
      let t, n;
      if (this.scopes)
        for (t = 0, n = this.scopes.length; t < n; t++)
          this.scopes[t].resume();
      for (t = 0, n = this.effects.length; t < n; t++)
        this.effects[t].resume();
    }
  }
  run(t) {
    if (this._active) {
      const n = Se;
      try {
        return Se = this, t();
      } finally {
        Se = n;
      }
    }
  }
  /**
   * This should only be called on non-detached scopes
   * @internal
   */
  on() {
    ++this._on === 1 && (this.prevScope = Se, Se = this);
  }
  /**
   * This should only be called on non-detached scopes
   * @internal
   */
  off() {
    this._on > 0 && --this._on === 0 && (Se = this.prevScope, this.prevScope = void 0);
  }
  stop(t) {
    if (this._active) {
      this._active = !1;
      let n, s;
      for (n = 0, s = this.effects.length; n < s; n++)
        this.effects[n].stop();
      for (this.effects.length = 0, n = 0, s = this.cleanups.length; n < s; n++)
        this.cleanups[n]();
      if (this.cleanups.length = 0, this.scopes) {
        for (n = 0, s = this.scopes.length; n < s; n++)
          this.scopes[n].stop(!0);
        this.scopes.length = 0;
      }
      if (!this.detached && this.parent && !t) {
        const r = this.parent.scopes.pop();
        r && r !== this && (this.parent.scopes[this.index] = r, r.index = this.index);
      }
      this.parent = void 0;
    }
  }
}
function Po(e) {
  return new $o(e);
}
function To() {
  return Se;
}
function hl(e, t = !1) {
  Se && Se.cleanups.push(e);
}
let pe;
const bs = /* @__PURE__ */ new WeakSet();
class Oo {
  constructor(t) {
    this.fn = t, this.deps = void 0, this.depsTail = void 0, this.flags = 5, this.next = void 0, this.cleanup = void 0, this.scheduler = void 0, Se && Se.active && Se.effects.push(this);
  }
  pause() {
    this.flags |= 64;
  }
  resume() {
    this.flags & 64 && (this.flags &= -65, bs.has(this) && (bs.delete(this), this.trigger()));
  }
  /**
   * @internal
   */
  notify() {
    this.flags & 2 && !(this.flags & 32) || this.flags & 8 || No(this);
  }
  run() {
    if (!(this.flags & 1))
      return this.fn();
    this.flags |= 2, br(this), Mo(this);
    const t = pe, n = We;
    pe = this, We = !0;
    try {
      return this.fn();
    } finally {
      Do(this), pe = t, We = n, this.flags &= -3;
    }
  }
  stop() {
    if (this.flags & 1) {
      for (let t = this.deps; t; t = t.nextDep)
        Zs(t);
      this.deps = this.depsTail = void 0, br(this), this.onStop && this.onStop(), this.flags &= -2;
    }
  }
  trigger() {
    this.flags & 64 ? bs.add(this) : this.scheduler ? this.scheduler() : this.runIfDirty();
  }
  /**
   * @internal
   */
  runIfDirty() {
    Ps(this) && this.run();
  }
  get dirty() {
    return Ps(this);
  }
}
let Io = 0, fn, dn;
function No(e, t = !1) {
  if (e.flags |= 8, t) {
    e.next = dn, dn = e;
    return;
  }
  e.next = fn, fn = e;
}
function Qs() {
  Io++;
}
function Xs() {
  if (--Io > 0)
    return;
  if (dn) {
    let t = dn;
    for (dn = void 0; t; ) {
      const n = t.next;
      t.next = void 0, t.flags &= -9, t = n;
    }
  }
  let e;
  for (; fn; ) {
    let t = fn;
    for (fn = void 0; t; ) {
      const n = t.next;
      if (t.next = void 0, t.flags &= -9, t.flags & 1)
        try {
          t.trigger();
        } catch (s) {
          e || (e = s);
        }
      t = n;
    }
  }
  if (e) throw e;
}
function Mo(e) {
  for (let t = e.deps; t; t = t.nextDep)
    t.version = -1, t.prevActiveLink = t.dep.activeLink, t.dep.activeLink = t;
}
function Do(e) {
  let t, n = e.depsTail, s = n;
  for (; s; ) {
    const r = s.prevDep;
    s.version === -1 ? (s === n && (n = r), Zs(s), pl(s)) : t = s, s.dep.activeLink = s.prevActiveLink, s.prevActiveLink = void 0, s = r;
  }
  e.deps = t, e.depsTail = n;
}
function Ps(e) {
  for (let t = e.deps; t; t = t.nextDep)
    if (t.dep.version !== t.version || t.dep.computed && (jo(t.dep.computed) || t.dep.version !== t.version))
      return !0;
  return !!e._dirty;
}
function jo(e) {
  if (e.flags & 4 && !(e.flags & 16) || (e.flags &= -17, e.globalVersion === _n) || (e.globalVersion = _n, !e.isSSR && e.flags & 128 && (!e.deps && !e._dirty || !Ps(e))))
    return;
  e.flags |= 2;
  const t = e.dep, n = pe, s = We;
  pe = e, We = !0;
  try {
    Mo(e);
    const r = e.fn(e._value);
    (t.version === 0 || At(r, e._value)) && (e.flags |= 128, e._value = r, t.version++);
  } catch (r) {
    throw t.version++, r;
  } finally {
    pe = n, We = s, Do(e), e.flags &= -3;
  }
}
function Zs(e, t = !1) {
  const { dep: n, prevSub: s, nextSub: r } = e;
  if (s && (s.nextSub = r, e.prevSub = void 0), r && (r.prevSub = s, e.nextSub = void 0), n.subs === e && (n.subs = s, !s && n.computed)) {
    n.computed.flags &= -5;
    for (let o = n.computed.deps; o; o = o.nextDep)
      Zs(o, !0);
  }
  !t && !--n.sc && n.map && n.map.delete(n.key);
}
function pl(e) {
  const { prevDep: t, nextDep: n } = e;
  t && (t.nextDep = n, e.prevDep = void 0), n && (n.prevDep = t, e.nextDep = void 0);
}
let We = !0;
const Fo = [];
function mt() {
  Fo.push(We), We = !1;
}
function vt() {
  const e = Fo.pop();
  We = e === void 0 ? !0 : e;
}
function br(e) {
  const { cleanup: t } = e;
  if (e.cleanup = void 0, t) {
    const n = pe;
    pe = void 0;
    try {
      t();
    } finally {
      pe = n;
    }
  }
}
let _n = 0;
class gl {
  constructor(t, n) {
    this.sub = t, this.dep = n, this.version = n.version, this.nextDep = this.prevDep = this.nextSub = this.prevSub = this.prevActiveLink = void 0;
  }
}
class er {
  // TODO isolatedDeclarations "__v_skip"
  constructor(t) {
    this.computed = t, this.version = 0, this.activeLink = void 0, this.subs = void 0, this.map = void 0, this.key = void 0, this.sc = 0, this.__v_skip = !0;
  }
  track(t) {
    if (!pe || !We || pe === this.computed)
      return;
    let n = this.activeLink;
    if (n === void 0 || n.sub !== pe)
      n = this.activeLink = new gl(pe, this), pe.deps ? (n.prevDep = pe.depsTail, pe.depsTail.nextDep = n, pe.depsTail = n) : pe.deps = pe.depsTail = n, Lo(n);
    else if (n.version === -1 && (n.version = this.version, n.nextDep)) {
      const s = n.nextDep;
      s.prevDep = n.prevDep, n.prevDep && (n.prevDep.nextDep = s), n.prevDep = pe.depsTail, n.nextDep = void 0, pe.depsTail.nextDep = n, pe.depsTail = n, pe.deps === n && (pe.deps = s);
    }
    return n;
  }
  trigger(t) {
    this.version++, _n++, this.notify(t);
  }
  notify(t) {
    Qs();
    try {
      for (let n = this.subs; n; n = n.prevSub)
        n.sub.notify() && n.sub.dep.notify();
    } finally {
      Xs();
    }
  }
}
function Lo(e) {
  if (e.dep.sc++, e.sub.flags & 4) {
    const t = e.dep.computed;
    if (t && !e.dep.subs) {
      t.flags |= 20;
      for (let s = t.deps; s; s = s.nextDep)
        Lo(s);
    }
    const n = e.dep.subs;
    n !== e && (e.prevSub = n, n && (n.nextSub = e)), e.dep.subs = e;
  }
}
const Vn = /* @__PURE__ */ new WeakMap(), Dt = /* @__PURE__ */ Symbol(
  ""
), Ts = /* @__PURE__ */ Symbol(
  ""
), yn = /* @__PURE__ */ Symbol(
  ""
);
function Ae(e, t, n) {
  if (We && pe) {
    let s = Vn.get(e);
    s || Vn.set(e, s = /* @__PURE__ */ new Map());
    let r = s.get(n);
    r || (s.set(n, r = new er()), r.map = s, r.key = n), r.track();
  }
}
function dt(e, t, n, s, r, o) {
  const i = Vn.get(e);
  if (!i) {
    _n++;
    return;
  }
  const l = (c) => {
    c && c.trigger();
  };
  if (Qs(), t === "clear")
    i.forEach(l);
  else {
    const c = z(e), d = c && Zn(n);
    if (c && n === "length") {
      const u = Number(s);
      i.forEach((f, p) => {
        (p === "length" || p === yn || !ze(p) && p >= u) && l(f);
      });
    } else
      switch ((n !== void 0 || i.has(void 0)) && l(i.get(n)), d && l(i.get(yn)), t) {
        case "add":
          c ? d && l(i.get("length")) : (l(i.get(Dt)), qt(e) && l(i.get(Ts)));
          break;
        case "delete":
          c || (l(i.get(Dt)), qt(e) && l(i.get(Ts)));
          break;
        case "set":
          qt(e) && l(i.get(Dt));
          break;
      }
  }
  Xs();
}
function ml(e, t) {
  const n = Vn.get(e);
  return n && n.get(t);
}
function Ht(e) {
  const t = /* @__PURE__ */ le(e);
  return t === e ? t : (Ae(t, "iterate", yn), /* @__PURE__ */ Be(e) ? t : t.map(Je));
}
function is(e) {
  return Ae(e = /* @__PURE__ */ le(e), "iterate", yn), e;
}
function Ct(e, t) {
  return /* @__PURE__ */ bt(e) ? Yt(/* @__PURE__ */ gt(e) ? Je(t) : t) : Je(t);
}
const vl = {
  __proto__: null,
  [Symbol.iterator]() {
    return _s(this, Symbol.iterator, (e) => Ct(this, e));
  },
  concat(...e) {
    return Ht(this).concat(
      ...e.map((t) => z(t) ? Ht(t) : t)
    );
  },
  entries() {
    return _s(this, "entries", (e) => (e[1] = Ct(this, e[1]), e));
  },
  every(e, t) {
    return ct(this, "every", e, t, void 0, arguments);
  },
  filter(e, t) {
    return ct(
      this,
      "filter",
      e,
      t,
      (n) => n.map((s) => Ct(this, s)),
      arguments
    );
  },
  find(e, t) {
    return ct(
      this,
      "find",
      e,
      t,
      (n) => Ct(this, n),
      arguments
    );
  },
  findIndex(e, t) {
    return ct(this, "findIndex", e, t, void 0, arguments);
  },
  findLast(e, t) {
    return ct(
      this,
      "findLast",
      e,
      t,
      (n) => Ct(this, n),
      arguments
    );
  },
  findLastIndex(e, t) {
    return ct(this, "findLastIndex", e, t, void 0, arguments);
  },
  // flat, flatMap could benefit from ARRAY_ITERATE but are not straight-forward to implement
  forEach(e, t) {
    return ct(this, "forEach", e, t, void 0, arguments);
  },
  includes(...e) {
    return ys(this, "includes", e);
  },
  indexOf(...e) {
    return ys(this, "indexOf", e);
  },
  join(e) {
    return Ht(this).join(e);
  },
  // keys() iterator only reads `length`, no optimization required
  lastIndexOf(...e) {
    return ys(this, "lastIndexOf", e);
  },
  map(e, t) {
    return ct(this, "map", e, t, void 0, arguments);
  },
  pop() {
    return on(this, "pop");
  },
  push(...e) {
    return on(this, "push", e);
  },
  reduce(e, ...t) {
    return _r(this, "reduce", e, t);
  },
  reduceRight(e, ...t) {
    return _r(this, "reduceRight", e, t);
  },
  shift() {
    return on(this, "shift");
  },
  // slice could use ARRAY_ITERATE but also seems to beg for range tracking
  some(e, t) {
    return ct(this, "some", e, t, void 0, arguments);
  },
  splice(...e) {
    return on(this, "splice", e);
  },
  toReversed() {
    return Ht(this).toReversed();
  },
  toSorted(e) {
    return Ht(this).toSorted(e);
  },
  toSpliced(...e) {
    return Ht(this).toSpliced(...e);
  },
  unshift(...e) {
    return on(this, "unshift", e);
  },
  values() {
    return _s(this, "values", (e) => Ct(this, e));
  }
};
function _s(e, t, n) {
  const s = is(e), r = s[t]();
  return s !== e && !/* @__PURE__ */ Be(e) && (r._next = r.next, r.next = () => {
    const o = r._next();
    return o.done || (o.value = n(o.value)), o;
  }), r;
}
const bl = Array.prototype;
function ct(e, t, n, s, r, o) {
  const i = is(e), l = i !== e && !/* @__PURE__ */ Be(e), c = i[t];
  if (c !== bl[t]) {
    const f = c.apply(e, o);
    return l ? Je(f) : f;
  }
  let d = n;
  i !== e && (l ? d = function(f, p) {
    return n.call(this, Ct(e, f), p, e);
  } : n.length > 2 && (d = function(f, p) {
    return n.call(this, f, p, e);
  }));
  const u = c.call(i, d, s);
  return l && r ? r(u) : u;
}
function _r(e, t, n, s) {
  const r = is(e);
  let o = n;
  return r !== e && (/* @__PURE__ */ Be(e) ? n.length > 3 && (o = function(i, l, c) {
    return n.call(this, i, l, c, e);
  }) : o = function(i, l, c) {
    return n.call(this, i, Ct(e, l), c, e);
  }), r[t](o, ...s);
}
function ys(e, t, n) {
  const s = /* @__PURE__ */ le(e);
  Ae(s, "iterate", yn);
  const r = s[t](...n);
  return (r === -1 || r === !1) && /* @__PURE__ */ ls(n[0]) ? (n[0] = /* @__PURE__ */ le(n[0]), s[t](...n)) : r;
}
function on(e, t, n = []) {
  mt(), Qs();
  const s = (/* @__PURE__ */ le(e))[t].apply(e, n);
  return Xs(), vt(), s;
}
const _l = /* @__PURE__ */ qs("__proto__,__v_isRef,__isVue"), Bo = new Set(
  /* @__PURE__ */ Object.getOwnPropertyNames(Symbol).filter((e) => e !== "arguments" && e !== "caller").map((e) => Symbol[e]).filter(ze)
);
function yl(e) {
  ze(e) || (e = String(e));
  const t = /* @__PURE__ */ le(this);
  return Ae(t, "has", e), t.hasOwnProperty(e);
}
class Vo {
  constructor(t = !1, n = !1) {
    this._isReadonly = t, this._isShallow = n;
  }
  get(t, n, s) {
    if (n === "__v_skip") return t.__v_skip;
    const r = this._isReadonly, o = this._isShallow;
    if (n === "__v_isReactive")
      return !r;
    if (n === "__v_isReadonly")
      return r;
    if (n === "__v_isShallow")
      return o;
    if (n === "__v_raw")
      return s === (r ? o ? Pl : Go : o ? Ko : Uo).get(t) || // receiver is not the reactive proxy, but has the same prototype
      // this means the receiver is a user proxy of the reactive proxy
      Object.getPrototypeOf(t) === Object.getPrototypeOf(s) ? t : void 0;
    const i = z(t);
    if (!r) {
      let c;
      if (i && (c = vl[n]))
        return c;
      if (n === "hasOwnProperty")
        return yl;
    }
    const l = Reflect.get(
      t,
      n,
      // if this is a proxy wrapping a ref, return methods using the raw ref
      // as receiver so that we don't have to call `toRaw` on the ref in all
      // its class methods
      /* @__PURE__ */ ve(t) ? t : s
    );
    if ((ze(n) ? Bo.has(n) : _l(n)) || (r || Ae(t, "get", n), o))
      return l;
    if (/* @__PURE__ */ ve(l)) {
      const c = i && Zn(n) ? l : l.value;
      return r && de(c) ? /* @__PURE__ */ Is(c) : c;
    }
    return de(l) ? r ? /* @__PURE__ */ Is(l) : /* @__PURE__ */ nn(l) : l;
  }
}
class Ho extends Vo {
  constructor(t = !1) {
    super(!1, t);
  }
  set(t, n, s, r) {
    let o = t[n];
    const i = z(t) && Zn(n);
    if (!this._isShallow) {
      const d = /* @__PURE__ */ bt(o);
      if (!/* @__PURE__ */ Be(s) && !/* @__PURE__ */ bt(s) && (o = /* @__PURE__ */ le(o), s = /* @__PURE__ */ le(s)), !i && /* @__PURE__ */ ve(o) && !/* @__PURE__ */ ve(s))
        return d || (o.value = s), !0;
    }
    const l = i ? Number(n) < t.length : ce(t, n), c = Reflect.set(
      t,
      n,
      s,
      /* @__PURE__ */ ve(t) ? t : r
    );
    return t === /* @__PURE__ */ le(r) && (l ? At(s, o) && dt(t, "set", n, s) : dt(t, "add", n, s)), c;
  }
  deleteProperty(t, n) {
    const s = ce(t, n);
    t[n];
    const r = Reflect.deleteProperty(t, n);
    return r && s && dt(t, "delete", n, void 0), r;
  }
  has(t, n) {
    const s = Reflect.has(t, n);
    return (!ze(n) || !Bo.has(n)) && Ae(t, "has", n), s;
  }
  ownKeys(t) {
    return Ae(
      t,
      "iterate",
      z(t) ? "length" : Dt
    ), Reflect.ownKeys(t);
  }
}
class wl extends Vo {
  constructor(t = !1) {
    super(!0, t);
  }
  set(t, n) {
    return !0;
  }
  deleteProperty(t, n) {
    return !0;
  }
}
const kl = /* @__PURE__ */ new Ho(), Cl = /* @__PURE__ */ new wl(), xl = /* @__PURE__ */ new Ho(!0);
const Os = (e) => e, Pn = (e) => Reflect.getPrototypeOf(e);
function El(e, t, n) {
  return function(...s) {
    const r = this.__v_raw, o = /* @__PURE__ */ le(r), i = qt(o), l = e === "entries" || e === Symbol.iterator && i, c = e === "keys" && i, d = r[e](...s), u = n ? Os : t ? Yt : Je;
    return !t && Ae(
      o,
      "iterate",
      c ? Ts : Dt
    ), Ee(
      // inheriting all iterator properties
      Object.create(d),
      {
        // iterator protocol
        next() {
          const { value: f, done: p } = d.next();
          return p ? { value: f, done: p } : {
            value: l ? [u(f[0]), u(f[1])] : u(f),
            done: p
          };
        }
      }
    );
  };
}
function Tn(e) {
  return function(...t) {
    return e === "delete" ? !1 : e === "clear" ? void 0 : this;
  };
}
function Sl(e, t) {
  const n = {
    get(r) {
      const o = this.__v_raw, i = /* @__PURE__ */ le(o), l = /* @__PURE__ */ le(r);
      e || (At(r, l) && Ae(i, "get", r), Ae(i, "get", l));
      const { has: c } = Pn(i), d = t ? Os : e ? Yt : Je;
      if (c.call(i, r))
        return d(o.get(r));
      if (c.call(i, l))
        return d(o.get(l));
      o !== i && o.get(r);
    },
    get size() {
      const r = this.__v_raw;
      return !e && Ae(/* @__PURE__ */ le(r), "iterate", Dt), r.size;
    },
    has(r) {
      const o = this.__v_raw, i = /* @__PURE__ */ le(o), l = /* @__PURE__ */ le(r);
      return e || (At(r, l) && Ae(i, "has", r), Ae(i, "has", l)), r === l ? o.has(r) : o.has(r) || o.has(l);
    },
    forEach(r, o) {
      const i = this, l = i.__v_raw, c = /* @__PURE__ */ le(l), d = t ? Os : e ? Yt : Je;
      return !e && Ae(c, "iterate", Dt), l.forEach((u, f) => r.call(o, d(u), d(f), i));
    }
  };
  return Ee(
    n,
    e ? {
      add: Tn("add"),
      set: Tn("set"),
      delete: Tn("delete"),
      clear: Tn("clear")
    } : {
      add(r) {
        !t && !/* @__PURE__ */ Be(r) && !/* @__PURE__ */ bt(r) && (r = /* @__PURE__ */ le(r));
        const o = /* @__PURE__ */ le(this);
        return Pn(o).has.call(o, r) || (o.add(r), dt(o, "add", r, r)), this;
      },
      set(r, o) {
        !t && !/* @__PURE__ */ Be(o) && !/* @__PURE__ */ bt(o) && (o = /* @__PURE__ */ le(o));
        const i = /* @__PURE__ */ le(this), { has: l, get: c } = Pn(i);
        let d = l.call(i, r);
        d || (r = /* @__PURE__ */ le(r), d = l.call(i, r));
        const u = c.call(i, r);
        return i.set(r, o), d ? At(o, u) && dt(i, "set", r, o) : dt(i, "add", r, o), this;
      },
      delete(r) {
        const o = /* @__PURE__ */ le(this), { has: i, get: l } = Pn(o);
        let c = i.call(o, r);
        c || (r = /* @__PURE__ */ le(r), c = i.call(o, r)), l && l.call(o, r);
        const d = o.delete(r);
        return c && dt(o, "delete", r, void 0), d;
      },
      clear() {
        const r = /* @__PURE__ */ le(this), o = r.size !== 0, i = r.clear();
        return o && dt(
          r,
          "clear",
          void 0,
          void 0
        ), i;
      }
    }
  ), [
    "keys",
    "values",
    "entries",
    Symbol.iterator
  ].forEach((r) => {
    n[r] = El(r, e, t);
  }), n;
}
function tr(e, t) {
  const n = Sl(e, t);
  return (s, r, o) => r === "__v_isReactive" ? !e : r === "__v_isReadonly" ? e : r === "__v_raw" ? s : Reflect.get(
    ce(n, r) && r in s ? n : s,
    r,
    o
  );
}
const Al = {
  get: /* @__PURE__ */ tr(!1, !1)
}, Rl = {
  get: /* @__PURE__ */ tr(!1, !0)
}, $l = {
  get: /* @__PURE__ */ tr(!0, !1)
};
const Uo = /* @__PURE__ */ new WeakMap(), Ko = /* @__PURE__ */ new WeakMap(), Go = /* @__PURE__ */ new WeakMap(), Pl = /* @__PURE__ */ new WeakMap();
function Tl(e) {
  switch (e) {
    case "Object":
    case "Array":
      return 1;
    case "Map":
    case "Set":
    case "WeakMap":
    case "WeakSet":
      return 2;
    default:
      return 0;
  }
}
function Ol(e) {
  return e.__v_skip || !Object.isExtensible(e) ? 0 : Tl(sl(e));
}
// @__NO_SIDE_EFFECTS__
function nn(e) {
  return /* @__PURE__ */ bt(e) ? e : nr(
    e,
    !1,
    kl,
    Al,
    Uo
  );
}
// @__NO_SIDE_EFFECTS__
function Wo(e) {
  return nr(
    e,
    !1,
    xl,
    Rl,
    Ko
  );
}
// @__NO_SIDE_EFFECTS__
function Is(e) {
  return nr(
    e,
    !0,
    Cl,
    $l,
    Go
  );
}
function nr(e, t, n, s, r) {
  if (!de(e) || e.__v_raw && !(t && e.__v_isReactive))
    return e;
  const o = Ol(e);
  if (o === 0)
    return e;
  const i = r.get(e);
  if (i)
    return i;
  const l = new Proxy(
    e,
    o === 2 ? s : n
  );
  return r.set(e, l), l;
}
// @__NO_SIDE_EFFECTS__
function gt(e) {
  return /* @__PURE__ */ bt(e) ? /* @__PURE__ */ gt(e.__v_raw) : !!(e && e.__v_isReactive);
}
// @__NO_SIDE_EFFECTS__
function bt(e) {
  return !!(e && e.__v_isReadonly);
}
// @__NO_SIDE_EFFECTS__
function Be(e) {
  return !!(e && e.__v_isShallow);
}
// @__NO_SIDE_EFFECTS__
function ls(e) {
  return e ? !!e.__v_raw : !1;
}
// @__NO_SIDE_EFFECTS__
function le(e) {
  const t = e && e.__v_raw;
  return t ? /* @__PURE__ */ le(t) : e;
}
function sr(e) {
  return !ce(e, "__v_skip") && Object.isExtensible(e) && Eo(e, "__v_skip", !0), e;
}
const Je = (e) => de(e) ? /* @__PURE__ */ nn(e) : e, Yt = (e) => de(e) ? /* @__PURE__ */ Is(e) : e;
// @__NO_SIDE_EFFECTS__
function ve(e) {
  return e ? e.__v_isRef === !0 : !1;
}
// @__NO_SIDE_EFFECTS__
function oe(e) {
  return zo(e, !1);
}
// @__NO_SIDE_EFFECTS__
function qo(e) {
  return zo(e, !0);
}
function zo(e, t) {
  return /* @__PURE__ */ ve(e) ? e : new Il(e, t);
}
class Il {
  constructor(t, n) {
    this.dep = new er(), this.__v_isRef = !0, this.__v_isShallow = !1, this._rawValue = n ? t : /* @__PURE__ */ le(t), this._value = n ? t : Je(t), this.__v_isShallow = n;
  }
  get value() {
    return this.dep.track(), this._value;
  }
  set value(t) {
    const n = this._rawValue, s = this.__v_isShallow || /* @__PURE__ */ Be(t) || /* @__PURE__ */ bt(t);
    t = s ? t : /* @__PURE__ */ le(t), At(t, n) && (this._rawValue = t, this._value = s ? t : Je(t), this.dep.trigger());
  }
}
function Y(e) {
  return /* @__PURE__ */ ve(e) ? e.value : e;
}
const Nl = {
  get: (e, t, n) => t === "__v_raw" ? e : Y(Reflect.get(e, t, n)),
  set: (e, t, n, s) => {
    const r = e[t];
    return /* @__PURE__ */ ve(r) && !/* @__PURE__ */ ve(n) ? (r.value = n, !0) : Reflect.set(e, t, n, s);
  }
};
function Jo(e) {
  return /* @__PURE__ */ gt(e) ? e : new Proxy(e, Nl);
}
// @__NO_SIDE_EFFECTS__
function Ml(e) {
  const t = z(e) ? new Array(e.length) : {};
  for (const n in e)
    t[n] = jl(e, n);
  return t;
}
class Dl {
  constructor(t, n, s) {
    this._object = t, this._key = n, this._defaultValue = s, this.__v_isRef = !0, this._value = void 0, this._raw = /* @__PURE__ */ le(t);
    let r = !0, o = t;
    if (!z(t) || !Zn(String(n)))
      do
        r = !/* @__PURE__ */ ls(o) || /* @__PURE__ */ Be(o);
      while (r && (o = o.__v_raw));
    this._shallow = r;
  }
  get value() {
    let t = this._object[this._key];
    return this._shallow && (t = Y(t)), this._value = t === void 0 ? this._defaultValue : t;
  }
  set value(t) {
    if (this._shallow && /* @__PURE__ */ ve(this._raw[this._key])) {
      const n = this._object[this._key];
      if (/* @__PURE__ */ ve(n)) {
        n.value = t;
        return;
      }
    }
    this._object[this._key] = t;
  }
  get dep() {
    return ml(this._raw, this._key);
  }
}
function jl(e, t, n) {
  return new Dl(e, t, n);
}
class Fl {
  constructor(t, n, s) {
    this.fn = t, this.setter = n, this._value = void 0, this.dep = new er(this), this.__v_isRef = !0, this.deps = void 0, this.depsTail = void 0, this.flags = 16, this.globalVersion = _n - 1, this.next = void 0, this.effect = this, this.__v_isReadonly = !n, this.isSSR = s;
  }
  /**
   * @internal
   */
  notify() {
    if (this.flags |= 16, !(this.flags & 8) && // avoid infinite self recursion
    pe !== this)
      return No(this, !0), !0;
  }
  get value() {
    const t = this.dep.track();
    return jo(this), t && (t.version = this.dep.version), this._value;
  }
  set value(t) {
    this.setter && this.setter(t);
  }
}
// @__NO_SIDE_EFFECTS__
function Ll(e, t, n = !1) {
  let s, r;
  return X(e) ? s = e : (s = e.get, r = e.set), new Fl(s, r, n);
}
const On = {}, Hn = /* @__PURE__ */ new WeakMap();
let Mt;
function Bl(e, t = !1, n = Mt) {
  if (n) {
    let s = Hn.get(n);
    s || Hn.set(n, s = []), s.push(e);
  }
}
function Vl(e, t, n = fe) {
  const { immediate: s, deep: r, once: o, scheduler: i, augmentJob: l, call: c } = n, d = (M) => r ? M : /* @__PURE__ */ Be(M) || r === !1 || r === 0 ? ht(M, 1) : ht(M);
  let u, f, p, m, w = !1, y = !1;
  if (/* @__PURE__ */ ve(e) ? (f = () => e.value, w = /* @__PURE__ */ Be(e)) : /* @__PURE__ */ gt(e) ? (f = () => d(e), w = !0) : z(e) ? (y = !0, w = e.some((M) => /* @__PURE__ */ gt(M) || /* @__PURE__ */ Be(M)), f = () => e.map((M) => {
    if (/* @__PURE__ */ ve(M))
      return M.value;
    if (/* @__PURE__ */ gt(M))
      return d(M);
    if (X(M))
      return c ? c(M, 2) : M();
  })) : X(e) ? t ? f = c ? () => c(e, 2) : e : f = () => {
    if (p) {
      mt();
      try {
        p();
      } finally {
        vt();
      }
    }
    const M = Mt;
    Mt = u;
    try {
      return c ? c(e, 3, [m]) : e(m);
    } finally {
      Mt = M;
    }
  } : f = ot, t && r) {
    const M = f, j = r === !0 ? 1 / 0 : r;
    f = () => ht(M(), j);
  }
  const E = To(), $ = () => {
    u.stop(), E && E.active && Js(E.effects, u);
  };
  if (o && t) {
    const M = t;
    t = (...j) => {
      M(...j), $();
    };
  }
  let O = y ? new Array(e.length).fill(On) : On;
  const V = (M) => {
    if (!(!(u.flags & 1) || !u.dirty && !M))
      if (t) {
        const j = u.run();
        if (r || w || (y ? j.some((B, N) => At(B, O[N])) : At(j, O))) {
          p && p();
          const B = Mt;
          Mt = u;
          try {
            const N = [
              j,
              // pass undefined as the old value when it's changed for the first time
              O === On ? void 0 : y && O[0] === On ? [] : O,
              m
            ];
            O = j, c ? c(t, 3, N) : (
              // @ts-expect-error
              t(...N)
            );
          } finally {
            Mt = B;
          }
        }
      } else
        u.run();
  };
  return l && l(V), u = new Oo(f), u.scheduler = i ? () => i(V, !1) : V, m = (M) => Bl(M, !1, u), p = u.onStop = () => {
    const M = Hn.get(u);
    if (M) {
      if (c)
        c(M, 4);
      else
        for (const j of M) j();
      Hn.delete(u);
    }
  }, t ? s ? V(!0) : O = u.run() : i ? i(V.bind(null, !0), !0) : u.run(), $.pause = u.pause.bind(u), $.resume = u.resume.bind(u), $.stop = $, $;
}
function ht(e, t = 1 / 0, n) {
  if (t <= 0 || !de(e) || e.__v_skip || (n = n || /* @__PURE__ */ new Map(), (n.get(e) || 0) >= t))
    return e;
  if (n.set(e, t), t--, /* @__PURE__ */ ve(e))
    ht(e.value, t, n);
  else if (z(e))
    for (let s = 0; s < e.length; s++)
      ht(e[s], t, n);
  else if (tn(e) || qt(e))
    e.forEach((s) => {
      ht(s, t, n);
    });
  else if (xo(e)) {
    for (const s in e)
      ht(e[s], t, n);
    for (const s of Object.getOwnPropertySymbols(e))
      Object.prototype.propertyIsEnumerable.call(e, s) && ht(e[s], t, n);
  }
  return e;
}
function Rn(e, t, n, s) {
  try {
    return s ? e(...s) : e();
  } catch (r) {
    as(r, t, n);
  }
}
function lt(e, t, n, s) {
  if (X(e)) {
    const r = Rn(e, t, n, s);
    return r && ko(r) && r.catch((o) => {
      as(o, t, n);
    }), r;
  }
  if (z(e)) {
    const r = [];
    for (let o = 0; o < e.length; o++)
      r.push(lt(e[o], t, n, s));
    return r;
  }
}
function as(e, t, n, s = !0) {
  const r = t ? t.vnode : null, { errorHandler: o, throwUnhandledErrorInProduction: i } = t && t.appContext.config || fe;
  if (t) {
    let l = t.parent;
    const c = t.proxy, d = `https://vuejs.org/error-reference/#runtime-${n}`;
    for (; l; ) {
      const u = l.ec;
      if (u) {
        for (let f = 0; f < u.length; f++)
          if (u[f](e, c, d) === !1)
            return;
      }
      l = l.parent;
    }
    if (o) {
      mt(), Rn(o, null, 10, [
        e,
        c,
        d
      ]), vt();
      return;
    }
  }
  Hl(e, n, r, s, i);
}
function Hl(e, t, n, s = !0, r = !1) {
  if (r)
    throw e;
  console.error(e);
}
const Ie = [];
let nt = -1;
const zt = [];
let xt = null, Kt = 0;
const Yo = /* @__PURE__ */ Promise.resolve();
let Un = null;
function $t(e) {
  const t = Un || Yo;
  return e ? t.then(this ? e.bind(this) : e) : t;
}
function Ul(e) {
  let t = nt + 1, n = Ie.length;
  for (; t < n; ) {
    const s = t + n >>> 1, r = Ie[s], o = wn(r);
    o < e || o === e && r.flags & 2 ? t = s + 1 : n = s;
  }
  return t;
}
function rr(e) {
  if (!(e.flags & 1)) {
    const t = wn(e), n = Ie[Ie.length - 1];
    !n || // fast path when the job id is larger than the tail
    !(e.flags & 2) && t >= wn(n) ? Ie.push(e) : Ie.splice(Ul(t), 0, e), e.flags |= 1, Qo();
  }
}
function Qo() {
  Un || (Un = Yo.then(Zo));
}
function Kl(e) {
  z(e) ? zt.push(...e) : xt && e.id === -1 ? xt.splice(Kt + 1, 0, e) : e.flags & 1 || (zt.push(e), e.flags |= 1), Qo();
}
function yr(e, t, n = nt + 1) {
  for (; n < Ie.length; n++) {
    const s = Ie[n];
    if (s && s.flags & 2) {
      if (e && s.id !== e.uid)
        continue;
      Ie.splice(n, 1), n--, s.flags & 4 && (s.flags &= -2), s(), s.flags & 4 || (s.flags &= -2);
    }
  }
}
function Xo(e) {
  if (zt.length) {
    const t = [...new Set(zt)].sort(
      (n, s) => wn(n) - wn(s)
    );
    if (zt.length = 0, xt) {
      xt.push(...t);
      return;
    }
    for (xt = t, Kt = 0; Kt < xt.length; Kt++) {
      const n = xt[Kt];
      n.flags & 4 && (n.flags &= -2), n.flags & 8 || n(), n.flags &= -2;
    }
    xt = null, Kt = 0;
  }
}
const wn = (e) => e.id == null ? e.flags & 2 ? -1 : 1 / 0 : e.id;
function Zo(e) {
  try {
    for (nt = 0; nt < Ie.length; nt++) {
      const t = Ie[nt];
      t && !(t.flags & 8) && (t.flags & 4 && (t.flags &= -2), Rn(
        t,
        t.i,
        t.i ? 15 : 14
      ), t.flags & 4 || (t.flags &= -2));
    }
  } finally {
    for (; nt < Ie.length; nt++) {
      const t = Ie[nt];
      t && (t.flags &= -2);
    }
    nt = -1, Ie.length = 0, Xo(), Un = null, (Ie.length || zt.length) && Zo();
  }
}
let xe = null, ei = null;
function Kn(e) {
  const t = xe;
  return xe = e, ei = e && e.type.__scopeId || null, t;
}
function ti(e, t = xe, n) {
  if (!t || e._n)
    return e;
  const s = (...r) => {
    s._d && zn(-1);
    const o = Kn(t);
    let i;
    try {
      i = e(...r);
    } finally {
      Kn(o), s._d && zn(1);
    }
    return i;
  };
  return s._n = !0, s._c = !0, s._d = !0, s;
}
function Gn(e, t) {
  if (xe === null)
    return e;
  const n = ds(xe), s = e.dirs || (e.dirs = []);
  for (let r = 0; r < t.length; r++) {
    let [o, i, l, c = fe] = t[r];
    o && (X(o) && (o = {
      mounted: o,
      updated: o
    }), o.deep && ht(i), s.push({
      dir: o,
      instance: n,
      value: i,
      oldValue: void 0,
      arg: l,
      modifiers: c
    }));
  }
  return e;
}
function It(e, t, n, s) {
  const r = e.dirs, o = t && t.dirs;
  for (let i = 0; i < r.length; i++) {
    const l = r[i];
    o && (l.oldValue = o[i].value);
    let c = l.dir[s];
    c && (mt(), lt(c, n, 8, [
      e.el,
      l,
      e,
      t
    ]), vt());
  }
}
function Dn(e, t) {
  if (Re) {
    let n = Re.provides;
    const s = Re.parent && Re.parent.provides;
    s === n && (n = Re.provides = Object.create(s)), n[e] = t;
  }
}
function it(e, t, n = !1) {
  const s = Ti();
  if (s || jt) {
    let r = jt ? jt._context.provides : s ? s.parent == null || s.ce ? s.vnode.appContext && s.vnode.appContext.provides : s.parent.provides : void 0;
    if (r && e in r)
      return r[e];
    if (arguments.length > 1)
      return n && X(t) ? t.call(s && s.proxy) : t;
  }
}
function Gl() {
  return !!(Ti() || jt);
}
const Wl = /* @__PURE__ */ Symbol.for("v-scx"), ql = () => it(Wl);
function Rt(e, t, n) {
  return ni(e, t, n);
}
function ni(e, t, n = fe) {
  const { immediate: s, deep: r, flush: o, once: i } = n, l = Ee({}, n), c = t && s || !t && o !== "post";
  let d;
  if (En) {
    if (o === "sync") {
      const m = ql();
      d = m.__watcherHandles || (m.__watcherHandles = []);
    } else if (!c) {
      const m = () => {
      };
      return m.stop = ot, m.resume = ot, m.pause = ot, m;
    }
  }
  const u = Re;
  l.call = (m, w, y) => lt(m, u, w, y);
  let f = !1;
  o === "post" ? l.scheduler = (m) => {
    Te(m, u && u.suspense);
  } : o !== "sync" && (f = !0, l.scheduler = (m, w) => {
    w ? m() : rr(m);
  }), l.augmentJob = (m) => {
    t && (m.flags |= 4), f && (m.flags |= 2, u && (m.id = u.uid, m.i = u));
  };
  const p = Vl(e, t, l);
  return En && (d ? d.push(p) : c && p()), p;
}
function zl(e, t, n) {
  const s = this.proxy, r = be(e) ? e.includes(".") ? si(s, e) : () => s[e] : e.bind(s, s);
  let o;
  X(t) ? o = t : (o = t.handler, n = t);
  const i = $n(this), l = ni(r, o.bind(s), n);
  return i(), l;
}
function si(e, t) {
  const n = t.split(".");
  return () => {
    let s = e;
    for (let r = 0; r < n.length && s; r++)
      s = s[n[r]];
    return s;
  };
}
const ri = /* @__PURE__ */ Symbol("_vte"), Jl = (e) => e.__isTeleport, hn = (e) => e && (e.disabled || e.disabled === ""), wr = (e) => e && (e.defer || e.defer === ""), kr = (e) => typeof SVGElement < "u" && e instanceof SVGElement, Cr = (e) => typeof MathMLElement == "function" && e instanceof MathMLElement, Ns = (e, t) => {
  const n = e && e.to;
  return be(n) ? t ? t(n) : null : n;
}, oi = {
  name: "Teleport",
  __isTeleport: !0,
  process(e, t, n, s, r, o, i, l, c, d) {
    const {
      mc: u,
      pc: f,
      pbc: p,
      o: { insert: m, querySelector: w, createText: y, createComment: E }
    } = d, $ = hn(t.props);
    let { shapeFlag: O, children: V, dynamicChildren: M } = t;
    if (e == null) {
      const j = t.el = y(""), B = t.anchor = y("");
      m(j, n, s), m(B, n, s);
      const N = (U, ne) => {
        O & 16 && u(
          V,
          U,
          ne,
          r,
          o,
          i,
          l,
          c
        );
      }, F = () => {
        const U = t.target = Ns(t.props, w), ne = ii(U, t, y, m);
        U && (i !== "svg" && kr(U) ? i = "svg" : i !== "mathml" && Cr(U) && (i = "mathml"), r && r.isCE && (r.ce._teleportTargets || (r.ce._teleportTargets = /* @__PURE__ */ new Set())).add(U), $ || (N(U, ne), jn(t, !1)));
      };
      $ && (N(n, B), jn(t, !0)), wr(t.props) ? (t.el.__isMounted = !1, Te(() => {
        F(), delete t.el.__isMounted;
      }, o)) : F();
    } else {
      if (wr(t.props) && e.el.__isMounted === !1) {
        Te(() => {
          oi.process(
            e,
            t,
            n,
            s,
            r,
            o,
            i,
            l,
            c,
            d
          );
        }, o);
        return;
      }
      t.el = e.el, t.targetStart = e.targetStart;
      const j = t.anchor = e.anchor, B = t.target = e.target, N = t.targetAnchor = e.targetAnchor, F = hn(e.props), U = F ? n : B, ne = F ? j : N;
      if (i === "svg" || kr(B) ? i = "svg" : (i === "mathml" || Cr(B)) && (i = "mathml"), M ? (p(
        e.dynamicChildren,
        M,
        U,
        r,
        o,
        i,
        l
      ), ar(e, t, !0)) : c || f(
        e,
        t,
        U,
        ne,
        r,
        o,
        i,
        l,
        !1
      ), $)
        F ? t.props && e.props && t.props.to !== e.props.to && (t.props.to = e.props.to) : In(
          t,
          n,
          j,
          d,
          1
        );
      else if ((t.props && t.props.to) !== (e.props && e.props.to)) {
        const ge = t.target = Ns(
          t.props,
          w
        );
        ge && In(
          t,
          ge,
          null,
          d,
          0
        );
      } else F && In(
        t,
        B,
        N,
        d,
        1
      );
      jn(t, $);
    }
  },
  remove(e, t, n, { um: s, o: { remove: r } }, o) {
    const {
      shapeFlag: i,
      children: l,
      anchor: c,
      targetStart: d,
      targetAnchor: u,
      target: f,
      props: p
    } = e;
    if (f && (r(d), r(u)), o && r(c), i & 16) {
      const m = o || !hn(p);
      for (let w = 0; w < l.length; w++) {
        const y = l[w];
        s(
          y,
          t,
          n,
          m,
          !!y.dynamicChildren
        );
      }
    }
  },
  move: In,
  hydrate: Yl
};
function In(e, t, n, { o: { insert: s }, m: r }, o = 2) {
  o === 0 && s(e.targetAnchor, t, n);
  const { el: i, anchor: l, shapeFlag: c, children: d, props: u } = e, f = o === 2;
  if (f && s(i, t, n), (!f || hn(u)) && c & 16)
    for (let p = 0; p < d.length; p++)
      r(
        d[p],
        t,
        n,
        2
      );
  f && s(l, t, n);
}
function Yl(e, t, n, s, r, o, {
  o: { nextSibling: i, parentNode: l, querySelector: c, insert: d, createText: u }
}, f) {
  function p(y, E, $, O) {
    E.anchor = f(
      i(y),
      E,
      l(y),
      n,
      s,
      r,
      o
    ), E.targetStart = $, E.targetAnchor = O;
  }
  const m = t.target = Ns(
    t.props,
    c
  ), w = hn(t.props);
  if (m) {
    const y = m._lpa || m.firstChild;
    if (t.shapeFlag & 16)
      if (w)
        p(
          e,
          t,
          y,
          y && i(y)
        );
      else {
        t.anchor = i(e);
        let E = y;
        for (; E; ) {
          if (E && E.nodeType === 8) {
            if (E.data === "teleport start anchor")
              t.targetStart = E;
            else if (E.data === "teleport anchor") {
              t.targetAnchor = E, m._lpa = t.targetAnchor && i(t.targetAnchor);
              break;
            }
          }
          E = i(E);
        }
        t.targetAnchor || ii(m, t, u, d), f(
          y && i(y),
          t,
          m,
          n,
          s,
          r,
          o
        );
      }
    jn(t, w);
  } else w && t.shapeFlag & 16 && p(e, t, e, i(e));
  return t.anchor && i(t.anchor);
}
const Ql = oi;
function jn(e, t) {
  const n = e.ctx;
  if (n && n.ut) {
    let s, r;
    for (t ? (s = e.el, r = e.anchor) : (s = e.targetStart, r = e.targetAnchor); s && s !== r; )
      s.nodeType === 1 && s.setAttribute("data-v-owner", n.uid), s = s.nextSibling;
    n.ut();
  }
}
function ii(e, t, n, s) {
  const r = t.targetStart = n(""), o = t.targetAnchor = n("");
  return r[ri] = o, e && (s(r, e), s(o, e)), o;
}
const Xl = /* @__PURE__ */ Symbol("_leaveCb");
function or(e, t) {
  e.shapeFlag & 6 && e.component ? (e.transition = t, or(e.component.subTree, t)) : e.shapeFlag & 128 ? (e.ssContent.transition = t.clone(e.ssContent), e.ssFallback.transition = t.clone(e.ssFallback)) : e.transition = t;
}
// @__NO_SIDE_EFFECTS__
function li(e, t) {
  return X(e) ? (
    // #8236: extend call and options.name access are considered side-effects
    // by Rollup, so we have to wrap it in a pure-annotated IIFE.
    Ee({ name: e.name }, t, { setup: e })
  ) : e;
}
function ai(e) {
  e.ids = [e.ids[0] + e.ids[2]++ + "-", 0, 0];
}
const Wn = /* @__PURE__ */ new WeakMap();
function pn(e, t, n, s, r = !1) {
  if (z(e)) {
    e.forEach(
      (w, y) => pn(
        w,
        t && (z(t) ? t[y] : t),
        n,
        s,
        r
      )
    );
    return;
  }
  if (Jt(s) && !r) {
    s.shapeFlag & 512 && s.type.__asyncResolved && s.component.subTree.component && pn(e, t, n, s.component.subTree);
    return;
  }
  const o = s.shapeFlag & 4 ? ds(s.component) : s.el, i = r ? null : o, { i: l, r: c } = e, d = t && t.r, u = l.refs === fe ? l.refs = {} : l.refs, f = l.setupState, p = /* @__PURE__ */ le(f), m = f === fe ? wo : (w) => ce(p, w);
  if (d != null && d !== c) {
    if (xr(t), be(d))
      u[d] = null, m(d) && (f[d] = null);
    else if (/* @__PURE__ */ ve(d)) {
      d.value = null;
      const w = t;
      w.k && (u[w.k] = null);
    }
  }
  if (X(c))
    Rn(c, l, 12, [i, u]);
  else {
    const w = be(c), y = /* @__PURE__ */ ve(c);
    if (w || y) {
      const E = () => {
        if (e.f) {
          const $ = w ? m(c) ? f[c] : u[c] : c.value;
          if (r)
            z($) && Js($, o);
          else if (z($))
            $.includes(o) || $.push(o);
          else if (w)
            u[c] = [o], m(c) && (f[c] = u[c]);
          else {
            const O = [o];
            c.value = O, e.k && (u[e.k] = O);
          }
        } else w ? (u[c] = i, m(c) && (f[c] = i)) : y && (c.value = i, e.k && (u[e.k] = i));
      };
      if (i) {
        const $ = () => {
          E(), Wn.delete(e);
        };
        $.id = -1, Wn.set(e, $), Te($, n);
      } else
        xr(e), E();
    }
  }
}
function xr(e) {
  const t = Wn.get(e);
  t && (t.flags |= 8, Wn.delete(e));
}
ss().requestIdleCallback;
ss().cancelIdleCallback;
const Jt = (e) => !!e.type.__asyncLoader, ci = (e) => e.type.__isKeepAlive;
function Zl(e, t) {
  ui(e, "a", t);
}
function ea(e, t) {
  ui(e, "da", t);
}
function ui(e, t, n = Re) {
  const s = e.__wdc || (e.__wdc = () => {
    let r = n;
    for (; r; ) {
      if (r.isDeactivated)
        return;
      r = r.parent;
    }
    return e();
  });
  if (cs(t, s, n), n) {
    let r = n.parent;
    for (; r && r.parent; )
      ci(r.parent.vnode) && ta(s, t, n, r), r = r.parent;
  }
}
function ta(e, t, n, s) {
  const r = cs(
    t,
    e,
    s,
    !0
    /* prepend */
  );
  fi(() => {
    Js(s[t], r);
  }, n);
}
function cs(e, t, n = Re, s = !1) {
  if (n) {
    const r = n[e] || (n[e] = []), o = t.__weh || (t.__weh = (...i) => {
      mt();
      const l = $n(n), c = lt(t, n, e, i);
      return l(), vt(), c;
    });
    return s ? r.unshift(o) : r.push(o), o;
  }
}
const yt = (e) => (t, n = Re) => {
  (!En || e === "sp") && cs(e, (...s) => t(...s), n);
}, na = yt("bm"), sn = yt("m"), sa = yt(
  "bu"
), ra = yt("u"), Lt = yt(
  "bum"
), fi = yt("um"), oa = yt(
  "sp"
), ia = yt("rtg"), la = yt("rtc");
function aa(e, t = Re) {
  cs("ec", e, t);
}
const ca = "components", di = /* @__PURE__ */ Symbol.for("v-ndc");
function ua(e) {
  return be(e) ? fa(ca, e, !1) || e : e || di;
}
function fa(e, t, n = !0, s = !1) {
  const r = xe || Re;
  if (r) {
    const o = r.type;
    {
      const l = Ja(
        o,
        !1
      );
      if (l && (l === t || l === Ke(t) || l === ts(Ke(t))))
        return o;
    }
    const i = (
      // local registration
      // check instance[type] first which is resolved for options API
      Er(r[e] || o[e], t) || // global registration
      Er(r.appContext[e], t)
    );
    return !i && s ? o : i;
  }
}
function Er(e, t) {
  return e && (e[t] || e[Ke(t)] || e[ts(Ke(t))]);
}
function ie(e, t, n, s) {
  let r;
  const o = n, i = z(e);
  if (i || be(e)) {
    const l = i && /* @__PURE__ */ gt(e);
    let c = !1, d = !1;
    l && (c = !/* @__PURE__ */ Be(e), d = /* @__PURE__ */ bt(e), e = is(e)), r = new Array(e.length);
    for (let u = 0, f = e.length; u < f; u++)
      r[u] = t(
        c ? d ? Yt(Je(e[u])) : Je(e[u]) : e[u],
        u,
        void 0,
        o
      );
  } else if (typeof e == "number") {
    r = new Array(e);
    for (let l = 0; l < e; l++)
      r[l] = t(l + 1, l, void 0, o);
  } else if (de(e))
    if (e[Symbol.iterator])
      r = Array.from(
        e,
        (l, c) => t(l, c, void 0, o)
      );
    else {
      const l = Object.keys(e);
      r = new Array(l.length);
      for (let c = 0, d = l.length; c < d; c++) {
        const u = l[c];
        r[c] = t(e[u], u, c, o);
      }
    }
  else
    r = [];
  return r;
}
function Ye(e, t, n = {}, s, r) {
  if (xe.ce || xe.parent && Jt(xe.parent) && xe.parent.ce) {
    const d = Object.keys(n).length > 0;
    return t !== "default" && (n.name = t), b(), Cn(
      K,
      null,
      [_e("slot", n, s)],
      d ? -2 : 64
    );
  }
  let o = e[t];
  o && o._c && (o._d = !1), b();
  const i = o && hi(o(n)), l = n.key || // slot content array of a dynamic conditional slot may have a branch
  // key attached in the `createSlots` helper, respect that
  i && i.key, c = Cn(
    K,
    {
      key: (l && !ze(l) ? l : `_${t}`) + // #7256 force differentiate fallback content from actual content
      (!i && s ? "_fb" : "")
    },
    i || [],
    i && e._ === 1 ? 64 : -2
  );
  return c.scopeId && (c.slotScopeIds = [c.scopeId + "-s"]), o && o._c && (o._d = !0), c;
}
function hi(e) {
  return e.some((t) => xn(t) ? !(t.type === _t || t.type === K && !hi(t.children)) : !0) ? e : null;
}
const Ms = (e) => e ? Oi(e) ? ds(e) : Ms(e.parent) : null, gn = (
  // Move PURE marker to new line to workaround compiler discarding it
  // due to type annotation
  /* @__PURE__ */ Ee(/* @__PURE__ */ Object.create(null), {
    $: (e) => e,
    $el: (e) => e.vnode.el,
    $data: (e) => e.data,
    $props: (e) => e.props,
    $attrs: (e) => e.attrs,
    $slots: (e) => e.slots,
    $refs: (e) => e.refs,
    $parent: (e) => Ms(e.parent),
    $root: (e) => Ms(e.root),
    $host: (e) => e.ce,
    $emit: (e) => e.emit,
    $options: (e) => gi(e),
    $forceUpdate: (e) => e.f || (e.f = () => {
      rr(e.update);
    }),
    $nextTick: (e) => e.n || (e.n = $t.bind(e.proxy)),
    $watch: (e) => zl.bind(e)
  })
), ws = (e, t) => e !== fe && !e.__isScriptSetup && ce(e, t), da = {
  get({ _: e }, t) {
    if (t === "__v_skip")
      return !0;
    const { ctx: n, setupState: s, data: r, props: o, accessCache: i, type: l, appContext: c } = e;
    if (t[0] !== "$") {
      const p = i[t];
      if (p !== void 0)
        switch (p) {
          case 1:
            return s[t];
          case 2:
            return r[t];
          case 4:
            return n[t];
          case 3:
            return o[t];
        }
      else {
        if (ws(s, t))
          return i[t] = 1, s[t];
        if (r !== fe && ce(r, t))
          return i[t] = 2, r[t];
        if (ce(o, t))
          return i[t] = 3, o[t];
        if (n !== fe && ce(n, t))
          return i[t] = 4, n[t];
        Ds && (i[t] = 0);
      }
    }
    const d = gn[t];
    let u, f;
    if (d)
      return t === "$attrs" && Ae(e.attrs, "get", ""), d(e);
    if (
      // css module (injected by vue-loader)
      (u = l.__cssModules) && (u = u[t])
    )
      return u;
    if (n !== fe && ce(n, t))
      return i[t] = 4, n[t];
    if (
      // global properties
      f = c.config.globalProperties, ce(f, t)
    )
      return f[t];
  },
  set({ _: e }, t, n) {
    const { data: s, setupState: r, ctx: o } = e;
    return ws(r, t) ? (r[t] = n, !0) : s !== fe && ce(s, t) ? (s[t] = n, !0) : ce(e.props, t) || t[0] === "$" && t.slice(1) in e ? !1 : (o[t] = n, !0);
  },
  has({
    _: { data: e, setupState: t, accessCache: n, ctx: s, appContext: r, props: o, type: i }
  }, l) {
    let c;
    return !!(n[l] || e !== fe && l[0] !== "$" && ce(e, l) || ws(t, l) || ce(o, l) || ce(s, l) || ce(gn, l) || ce(r.config.globalProperties, l) || (c = i.__cssModules) && c[l]);
  },
  defineProperty(e, t, n) {
    return n.get != null ? e._.accessCache[t] = 0 : ce(n, "value") && this.set(e, t, n.value, null), Reflect.defineProperty(e, t, n);
  }
};
function Sr(e) {
  return z(e) ? e.reduce(
    (t, n) => (t[n] = null, t),
    {}
  ) : e;
}
let Ds = !0;
function ha(e) {
  const t = gi(e), n = e.proxy, s = e.ctx;
  Ds = !1, t.beforeCreate && Ar(t.beforeCreate, e, "bc");
  const {
    // state
    data: r,
    computed: o,
    methods: i,
    watch: l,
    provide: c,
    inject: d,
    // lifecycle
    created: u,
    beforeMount: f,
    mounted: p,
    beforeUpdate: m,
    updated: w,
    activated: y,
    deactivated: E,
    beforeDestroy: $,
    beforeUnmount: O,
    destroyed: V,
    unmounted: M,
    render: j,
    renderTracked: B,
    renderTriggered: N,
    errorCaptured: F,
    serverPrefetch: U,
    // public API
    expose: ne,
    inheritAttrs: ge,
    // assets
    components: we,
    directives: ke,
    filters: at
  } = t;
  if (d && pa(d, s, null), i)
    for (const G in i) {
      const ee = i[G];
      X(ee) && (s[G] = ee.bind(n));
    }
  if (r) {
    const G = r.call(n, n);
    de(G) && (e.data = /* @__PURE__ */ nn(G));
  }
  if (Ds = !0, o)
    for (const G in o) {
      const ee = o[G], Ne = X(ee) ? ee.bind(n, n) : X(ee.get) ? ee.get.bind(n, n) : ot, $e = !X(ee) && X(ee.set) ? ee.set.bind(n) : ot, Ve = Ce({
        get: Ne,
        set: $e
      });
      Object.defineProperty(s, G, {
        enumerable: !0,
        configurable: !0,
        get: () => Ve.value,
        set: (Me) => Ve.value = Me
      });
    }
  if (l)
    for (const G in l)
      pi(l[G], s, n, G);
  if (c) {
    const G = X(c) ? c.call(n) : c;
    Reflect.ownKeys(G).forEach((ee) => {
      Dn(ee, G[ee]);
    });
  }
  u && Ar(u, e, "c");
  function Z(G, ee) {
    z(ee) ? ee.forEach((Ne) => G(Ne.bind(n))) : ee && G(ee.bind(n));
  }
  if (Z(na, f), Z(sn, p), Z(sa, m), Z(ra, w), Z(Zl, y), Z(ea, E), Z(aa, F), Z(la, B), Z(ia, N), Z(Lt, O), Z(fi, M), Z(oa, U), z(ne))
    if (ne.length) {
      const G = e.exposed || (e.exposed = {});
      ne.forEach((ee) => {
        Object.defineProperty(G, ee, {
          get: () => n[ee],
          set: (Ne) => n[ee] = Ne,
          enumerable: !0
        });
      });
    } else e.exposed || (e.exposed = {});
  j && e.render === ot && (e.render = j), ge != null && (e.inheritAttrs = ge), we && (e.components = we), ke && (e.directives = ke), U && ai(e);
}
function pa(e, t, n = ot) {
  z(e) && (e = js(e));
  for (const s in e) {
    const r = e[s];
    let o;
    de(r) ? "default" in r ? o = it(
      r.from || s,
      r.default,
      !0
    ) : o = it(r.from || s) : o = it(r), /* @__PURE__ */ ve(o) ? Object.defineProperty(t, s, {
      enumerable: !0,
      configurable: !0,
      get: () => o.value,
      set: (i) => o.value = i
    }) : t[s] = o;
  }
}
function Ar(e, t, n) {
  lt(
    z(e) ? e.map((s) => s.bind(t.proxy)) : e.bind(t.proxy),
    t,
    n
  );
}
function pi(e, t, n, s) {
  let r = s.includes(".") ? si(n, s) : () => n[s];
  if (be(e)) {
    const o = t[e];
    X(o) && Rt(r, o);
  } else if (X(e))
    Rt(r, e.bind(n));
  else if (de(e))
    if (z(e))
      e.forEach((o) => pi(o, t, n, s));
    else {
      const o = X(e.handler) ? e.handler.bind(n) : t[e.handler];
      X(o) && Rt(r, o, e);
    }
}
function gi(e) {
  const t = e.type, { mixins: n, extends: s } = t, {
    mixins: r,
    optionsCache: o,
    config: { optionMergeStrategies: i }
  } = e.appContext, l = o.get(t);
  let c;
  return l ? c = l : !r.length && !n && !s ? c = t : (c = {}, r.length && r.forEach(
    (d) => qn(c, d, i, !0)
  ), qn(c, t, i)), de(t) && o.set(t, c), c;
}
function qn(e, t, n, s = !1) {
  const { mixins: r, extends: o } = t;
  o && qn(e, o, n, !0), r && r.forEach(
    (i) => qn(e, i, n, !0)
  );
  for (const i in t)
    if (!(s && i === "expose")) {
      const l = ga[i] || n && n[i];
      e[i] = l ? l(e[i], t[i]) : t[i];
    }
  return e;
}
const ga = {
  data: Rr,
  props: $r,
  emits: $r,
  // objects
  methods: cn,
  computed: cn,
  // lifecycle
  beforeCreate: Pe,
  created: Pe,
  beforeMount: Pe,
  mounted: Pe,
  beforeUpdate: Pe,
  updated: Pe,
  beforeDestroy: Pe,
  beforeUnmount: Pe,
  destroyed: Pe,
  unmounted: Pe,
  activated: Pe,
  deactivated: Pe,
  errorCaptured: Pe,
  serverPrefetch: Pe,
  // assets
  components: cn,
  directives: cn,
  // watch
  watch: va,
  // provide / inject
  provide: Rr,
  inject: ma
};
function Rr(e, t) {
  return t ? e ? function() {
    return Ee(
      X(e) ? e.call(this, this) : e,
      X(t) ? t.call(this, this) : t
    );
  } : t : e;
}
function ma(e, t) {
  return cn(js(e), js(t));
}
function js(e) {
  if (z(e)) {
    const t = {};
    for (let n = 0; n < e.length; n++)
      t[e[n]] = e[n];
    return t;
  }
  return e;
}
function Pe(e, t) {
  return e ? [...new Set([].concat(e, t))] : t;
}
function cn(e, t) {
  return e ? Ee(/* @__PURE__ */ Object.create(null), e, t) : t;
}
function $r(e, t) {
  return e ? z(e) && z(t) ? [.../* @__PURE__ */ new Set([...e, ...t])] : Ee(
    /* @__PURE__ */ Object.create(null),
    Sr(e),
    Sr(t ?? {})
  ) : t;
}
function va(e, t) {
  if (!e) return t;
  if (!t) return e;
  const n = Ee(/* @__PURE__ */ Object.create(null), e);
  for (const s in t)
    n[s] = Pe(e[s], t[s]);
  return n;
}
function mi() {
  return {
    app: null,
    config: {
      isNativeTag: wo,
      performance: !1,
      globalProperties: {},
      optionMergeStrategies: {},
      errorHandler: void 0,
      warnHandler: void 0,
      compilerOptions: {}
    },
    mixins: [],
    components: {},
    directives: {},
    provides: /* @__PURE__ */ Object.create(null),
    optionsCache: /* @__PURE__ */ new WeakMap(),
    propsCache: /* @__PURE__ */ new WeakMap(),
    emitsCache: /* @__PURE__ */ new WeakMap()
  };
}
let ba = 0;
function _a(e, t) {
  return function(s, r = null) {
    X(s) || (s = Ee({}, s)), r != null && !de(r) && (r = null);
    const o = mi(), i = /* @__PURE__ */ new WeakSet(), l = [];
    let c = !1;
    const d = o.app = {
      _uid: ba++,
      _component: s,
      _props: r,
      _container: null,
      _context: o,
      _instance: null,
      version: Qa,
      get config() {
        return o.config;
      },
      set config(u) {
      },
      use(u, ...f) {
        return i.has(u) || (u && X(u.install) ? (i.add(u), u.install(d, ...f)) : X(u) && (i.add(u), u(d, ...f))), d;
      },
      mixin(u) {
        return o.mixins.includes(u) || o.mixins.push(u), d;
      },
      component(u, f) {
        return f ? (o.components[u] = f, d) : o.components[u];
      },
      directive(u, f) {
        return f ? (o.directives[u] = f, d) : o.directives[u];
      },
      mount(u, f, p) {
        if (!c) {
          const m = d._ceVNode || _e(s, r);
          return m.appContext = o, p === !0 ? p = "svg" : p === !1 && (p = void 0), e(m, u, p), c = !0, d._container = u, u.__vue_app__ = d, ds(m.component);
        }
      },
      onUnmount(u) {
        l.push(u);
      },
      unmount() {
        c && (lt(
          l,
          d._instance,
          16
        ), e(null, d._container), delete d._container.__vue_app__);
      },
      provide(u, f) {
        return o.provides[u] = f, d;
      },
      runWithContext(u) {
        const f = jt;
        jt = d;
        try {
          return u();
        } finally {
          jt = f;
        }
      }
    };
    return d;
  };
}
let jt = null;
const ya = (e, t) => t === "modelValue" || t === "model-value" ? e.modelModifiers : e[`${t}Modifiers`] || e[`${Ke(t)}Modifiers`] || e[`${Tt(t)}Modifiers`];
function wa(e, t, ...n) {
  if (e.isUnmounted) return;
  const s = e.vnode.props || fe;
  let r = n;
  const o = t.startsWith("update:"), i = o && ya(s, t.slice(7));
  i && (i.trim && (r = n.map((u) => be(u) ? u.trim() : u)), i.number && (r = n.map(ns)));
  let l, c = s[l = ms(t)] || // also try camelCase event handler (#2249)
  s[l = ms(Ke(t))];
  !c && o && (c = s[l = ms(Tt(t))]), c && lt(
    c,
    e,
    6,
    r
  );
  const d = s[l + "Once"];
  if (d) {
    if (!e.emitted)
      e.emitted = {};
    else if (e.emitted[l])
      return;
    e.emitted[l] = !0, lt(
      d,
      e,
      6,
      r
    );
  }
}
const ka = /* @__PURE__ */ new WeakMap();
function vi(e, t, n = !1) {
  const s = n ? ka : t.emitsCache, r = s.get(e);
  if (r !== void 0)
    return r;
  const o = e.emits;
  let i = {}, l = !1;
  if (!X(e)) {
    const c = (d) => {
      const u = vi(d, t, !0);
      u && (l = !0, Ee(i, u));
    };
    !n && t.mixins.length && t.mixins.forEach(c), e.extends && c(e.extends), e.mixins && e.mixins.forEach(c);
  }
  return !o && !l ? (de(e) && s.set(e, null), null) : (z(o) ? o.forEach((c) => i[c] = null) : Ee(i, o), de(e) && s.set(e, i), i);
}
function us(e, t) {
  return !e || !Xn(t) ? !1 : (t = t.slice(2).replace(/Once$/, ""), ce(e, t[0].toLowerCase() + t.slice(1)) || ce(e, Tt(t)) || ce(e, t));
}
function Pr(e) {
  const {
    type: t,
    vnode: n,
    proxy: s,
    withProxy: r,
    propsOptions: [o],
    slots: i,
    attrs: l,
    emit: c,
    render: d,
    renderCache: u,
    props: f,
    data: p,
    setupState: m,
    ctx: w,
    inheritAttrs: y
  } = e, E = Kn(e);
  let $, O;
  try {
    if (n.shapeFlag & 4) {
      const M = r || s, j = M;
      $ = rt(
        d.call(
          j,
          M,
          u,
          f,
          m,
          p,
          w
        )
      ), O = l;
    } else {
      const M = t;
      $ = rt(
        M.length > 1 ? M(
          f,
          { attrs: l, slots: i, emit: c }
        ) : M(
          f,
          null
        )
      ), O = t.props ? l : Ca(l);
    }
  } catch (M) {
    mn.length = 0, as(M, e, 1), $ = _e(_t);
  }
  let V = $;
  if (O && y !== !1) {
    const M = Object.keys(O), { shapeFlag: j } = V;
    M.length && j & 7 && (o && M.some(zs) && (O = xa(
      O,
      o
    )), V = Qt(V, O, !1, !0));
  }
  return n.dirs && (V = Qt(V, null, !1, !0), V.dirs = V.dirs ? V.dirs.concat(n.dirs) : n.dirs), n.transition && or(V, n.transition), $ = V, Kn(E), $;
}
const Ca = (e) => {
  let t;
  for (const n in e)
    (n === "class" || n === "style" || Xn(n)) && ((t || (t = {}))[n] = e[n]);
  return t;
}, xa = (e, t) => {
  const n = {};
  for (const s in e)
    (!zs(s) || !(s.slice(9) in t)) && (n[s] = e[s]);
  return n;
};
function Ea(e, t, n) {
  const { props: s, children: r, component: o } = e, { props: i, children: l, patchFlag: c } = t, d = o.emitsOptions;
  if (t.dirs || t.transition)
    return !0;
  if (n && c >= 0) {
    if (c & 1024)
      return !0;
    if (c & 16)
      return s ? Tr(s, i, d) : !!i;
    if (c & 8) {
      const u = t.dynamicProps;
      for (let f = 0; f < u.length; f++) {
        const p = u[f];
        if (i[p] !== s[p] && !us(d, p))
          return !0;
      }
    }
  } else
    return (r || l) && (!l || !l.$stable) ? !0 : s === i ? !1 : s ? i ? Tr(s, i, d) : !0 : !!i;
  return !1;
}
function Tr(e, t, n) {
  const s = Object.keys(t);
  if (s.length !== Object.keys(e).length)
    return !0;
  for (let r = 0; r < s.length; r++) {
    const o = s[r];
    if (t[o] !== e[o] && !us(n, o))
      return !0;
  }
  return !1;
}
function Sa({ vnode: e, parent: t }, n) {
  for (; t; ) {
    const s = t.subTree;
    if (s.suspense && s.suspense.activeBranch === e && (s.el = e.el), s === e)
      (e = t.vnode).el = n, t = t.parent;
    else
      break;
  }
}
const bi = {}, _i = () => Object.create(bi), yi = (e) => Object.getPrototypeOf(e) === bi;
function Aa(e, t, n, s = !1) {
  const r = {}, o = _i();
  e.propsDefaults = /* @__PURE__ */ Object.create(null), wi(e, t, r, o);
  for (const i in e.propsOptions[0])
    i in r || (r[i] = void 0);
  n ? e.props = s ? r : /* @__PURE__ */ Wo(r) : e.type.props ? e.props = r : e.props = o, e.attrs = o;
}
function Ra(e, t, n, s) {
  const {
    props: r,
    attrs: o,
    vnode: { patchFlag: i }
  } = e, l = /* @__PURE__ */ le(r), [c] = e.propsOptions;
  let d = !1;
  if (
    // always force full diff in dev
    // - #1942 if hmr is enabled with sfc component
    // - vite#872 non-sfc component used by sfc component
    (s || i > 0) && !(i & 16)
  ) {
    if (i & 8) {
      const u = e.vnode.dynamicProps;
      for (let f = 0; f < u.length; f++) {
        let p = u[f];
        if (us(e.emitsOptions, p))
          continue;
        const m = t[p];
        if (c)
          if (ce(o, p))
            m !== o[p] && (o[p] = m, d = !0);
          else {
            const w = Ke(p);
            r[w] = Fs(
              c,
              l,
              w,
              m,
              e,
              !1
            );
          }
        else
          m !== o[p] && (o[p] = m, d = !0);
      }
    }
  } else {
    wi(e, t, r, o) && (d = !0);
    let u;
    for (const f in l)
      (!t || // for camelCase
      !ce(t, f) && // it's possible the original props was passed in as kebab-case
      // and converted to camelCase (#955)
      ((u = Tt(f)) === f || !ce(t, u))) && (c ? n && // for camelCase
      (n[f] !== void 0 || // for kebab-case
      n[u] !== void 0) && (r[f] = Fs(
        c,
        l,
        f,
        void 0,
        e,
        !0
      )) : delete r[f]);
    if (o !== l)
      for (const f in o)
        (!t || !ce(t, f)) && (delete o[f], d = !0);
  }
  d && dt(e.attrs, "set", "");
}
function wi(e, t, n, s) {
  const [r, o] = e.propsOptions;
  let i = !1, l;
  if (t)
    for (let c in t) {
      if (un(c))
        continue;
      const d = t[c];
      let u;
      r && ce(r, u = Ke(c)) ? !o || !o.includes(u) ? n[u] = d : (l || (l = {}))[u] = d : us(e.emitsOptions, c) || (!(c in s) || d !== s[c]) && (s[c] = d, i = !0);
    }
  if (o) {
    const c = /* @__PURE__ */ le(n), d = l || fe;
    for (let u = 0; u < o.length; u++) {
      const f = o[u];
      n[f] = Fs(
        r,
        c,
        f,
        d[f],
        e,
        !ce(d, f)
      );
    }
  }
  return i;
}
function Fs(e, t, n, s, r, o) {
  const i = e[n];
  if (i != null) {
    const l = ce(i, "default");
    if (l && s === void 0) {
      const c = i.default;
      if (i.type !== Function && !i.skipFactory && X(c)) {
        const { propsDefaults: d } = r;
        if (n in d)
          s = d[n];
        else {
          const u = $n(r);
          s = d[n] = c.call(
            null,
            t
          ), u();
        }
      } else
        s = c;
      r.ce && r.ce._setProp(n, s);
    }
    i[
      0
      /* shouldCast */
    ] && (o && !l ? s = !1 : i[
      1
      /* shouldCastTrue */
    ] && (s === "" || s === Tt(n)) && (s = !0));
  }
  return s;
}
const $a = /* @__PURE__ */ new WeakMap();
function ki(e, t, n = !1) {
  const s = n ? $a : t.propsCache, r = s.get(e);
  if (r)
    return r;
  const o = e.props, i = {}, l = [];
  let c = !1;
  if (!X(e)) {
    const u = (f) => {
      c = !0;
      const [p, m] = ki(f, t, !0);
      Ee(i, p), m && l.push(...m);
    };
    !n && t.mixins.length && t.mixins.forEach(u), e.extends && u(e.extends), e.mixins && e.mixins.forEach(u);
  }
  if (!o && !c)
    return de(e) && s.set(e, Wt), Wt;
  if (z(o))
    for (let u = 0; u < o.length; u++) {
      const f = Ke(o[u]);
      Or(f) && (i[f] = fe);
    }
  else if (o)
    for (const u in o) {
      const f = Ke(u);
      if (Or(f)) {
        const p = o[u], m = i[f] = z(p) || X(p) ? { type: p } : Ee({}, p), w = m.type;
        let y = !1, E = !0;
        if (z(w))
          for (let $ = 0; $ < w.length; ++$) {
            const O = w[$], V = X(O) && O.name;
            if (V === "Boolean") {
              y = !0;
              break;
            } else V === "String" && (E = !1);
          }
        else
          y = X(w) && w.name === "Boolean";
        m[
          0
          /* shouldCast */
        ] = y, m[
          1
          /* shouldCastTrue */
        ] = E, (y || ce(m, "default")) && l.push(f);
      }
    }
  const d = [i, l];
  return de(e) && s.set(e, d), d;
}
function Or(e) {
  return e[0] !== "$" && !un(e);
}
const ir = (e) => e === "_" || e === "_ctx" || e === "$stable", lr = (e) => z(e) ? e.map(rt) : [rt(e)], Pa = (e, t, n) => {
  if (t._n)
    return t;
  const s = ti((...r) => lr(t(...r)), n);
  return s._c = !1, s;
}, Ci = (e, t, n) => {
  const s = e._ctx;
  for (const r in e) {
    if (ir(r)) continue;
    const o = e[r];
    if (X(o))
      t[r] = Pa(r, o, s);
    else if (o != null) {
      const i = lr(o);
      t[r] = () => i;
    }
  }
}, xi = (e, t) => {
  const n = lr(t);
  e.slots.default = () => n;
}, Ei = (e, t, n) => {
  for (const s in t)
    (n || !ir(s)) && (e[s] = t[s]);
}, Ta = (e, t, n) => {
  const s = e.slots = _i();
  if (e.vnode.shapeFlag & 32) {
    const r = t._;
    r ? (Ei(s, t, n), n && Eo(s, "_", r, !0)) : Ci(t, s);
  } else t && xi(e, t);
}, Oa = (e, t, n) => {
  const { vnode: s, slots: r } = e;
  let o = !0, i = fe;
  if (s.shapeFlag & 32) {
    const l = t._;
    l ? n && l === 1 ? o = !1 : Ei(r, t, n) : (o = !t.$stable, Ci(t, r)), i = t;
  } else t && (xi(e, t), i = { default: 1 });
  if (o)
    for (const l in r)
      !ir(l) && i[l] == null && delete r[l];
}, Te = ja;
function Ia(e) {
  return Na(e);
}
function Na(e, t) {
  const n = ss();
  n.__VUE__ = !0;
  const {
    insert: s,
    remove: r,
    patchProp: o,
    createElement: i,
    createText: l,
    createComment: c,
    setText: d,
    setElementText: u,
    parentNode: f,
    nextSibling: p,
    setScopeId: m = ot,
    insertStaticContent: w
  } = e, y = (h, g, v, k = null, S = null, C = null, I = void 0, T = null, P = !!g.dynamicChildren) => {
    if (h === g)
      return;
    h && !ln(h, g) && (k = x(h), Me(h, S, C, !0), h = null), g.patchFlag === -2 && (P = !1, g.dynamicChildren = null);
    const { type: R, ref: J, shapeFlag: L } = g;
    switch (R) {
      case fs:
        E(h, g, v, k);
        break;
      case _t:
        $(h, g, v, k);
        break;
      case Fn:
        h == null && O(g, v, k, I);
        break;
      case K:
        we(
          h,
          g,
          v,
          k,
          S,
          C,
          I,
          T,
          P
        );
        break;
      default:
        L & 1 ? j(
          h,
          g,
          v,
          k,
          S,
          C,
          I,
          T,
          P
        ) : L & 6 ? ke(
          h,
          g,
          v,
          k,
          S,
          C,
          I,
          T,
          P
        ) : (L & 64 || L & 128) && R.process(
          h,
          g,
          v,
          k,
          S,
          C,
          I,
          T,
          P,
          W
        );
    }
    J != null && S ? pn(J, h && h.ref, C, g || h, !g) : J == null && h && h.ref != null && pn(h.ref, null, C, h, !0);
  }, E = (h, g, v, k) => {
    if (h == null)
      s(
        g.el = l(g.children),
        v,
        k
      );
    else {
      const S = g.el = h.el;
      g.children !== h.children && d(S, g.children);
    }
  }, $ = (h, g, v, k) => {
    h == null ? s(
      g.el = c(g.children || ""),
      v,
      k
    ) : g.el = h.el;
  }, O = (h, g, v, k) => {
    [h.el, h.anchor] = w(
      h.children,
      g,
      v,
      k,
      h.el,
      h.anchor
    );
  }, V = ({ el: h, anchor: g }, v, k) => {
    let S;
    for (; h && h !== g; )
      S = p(h), s(h, v, k), h = S;
    s(g, v, k);
  }, M = ({ el: h, anchor: g }) => {
    let v;
    for (; h && h !== g; )
      v = p(h), r(h), h = v;
    r(g);
  }, j = (h, g, v, k, S, C, I, T, P) => {
    if (g.type === "svg" ? I = "svg" : g.type === "math" && (I = "mathml"), h == null)
      B(
        g,
        v,
        k,
        S,
        C,
        I,
        T,
        P
      );
    else {
      const R = h.el && h.el._isVueCE ? h.el : null;
      try {
        R && R._beginPatch(), U(
          h,
          g,
          S,
          C,
          I,
          T,
          P
        );
      } finally {
        R && R._endPatch();
      }
    }
  }, B = (h, g, v, k, S, C, I, T) => {
    let P, R;
    const { props: J, shapeFlag: L, transition: q, dirs: Q } = h;
    if (P = h.el = i(
      h.type,
      C,
      J && J.is,
      J
    ), L & 8 ? u(P, h.children) : L & 16 && F(
      h.children,
      P,
      null,
      k,
      S,
      ks(h, C),
      I,
      T
    ), Q && It(h, null, k, "created"), N(P, h, h.scopeId, I, k), J) {
      for (const he in J)
        he !== "value" && !un(he) && o(P, he, null, J[he], C, k);
      "value" in J && o(P, "value", null, J.value, C), (R = J.onVnodeBeforeMount) && tt(R, k, h);
    }
    Q && It(h, null, k, "beforeMount");
    const re = Ma(S, q);
    re && q.beforeEnter(P), s(P, g, v), ((R = J && J.onVnodeMounted) || re || Q) && Te(() => {
      R && tt(R, k, h), re && q.enter(P), Q && It(h, null, k, "mounted");
    }, S);
  }, N = (h, g, v, k, S) => {
    if (v && m(h, v), k)
      for (let C = 0; C < k.length; C++)
        m(h, k[C]);
    if (S) {
      let C = S.subTree;
      if (g === C || Ri(C.type) && (C.ssContent === g || C.ssFallback === g)) {
        const I = S.vnode;
        N(
          h,
          I,
          I.scopeId,
          I.slotScopeIds,
          S.parent
        );
      }
    }
  }, F = (h, g, v, k, S, C, I, T, P = 0) => {
    for (let R = P; R < h.length; R++) {
      const J = h[R] = T ? Et(h[R]) : rt(h[R]);
      y(
        null,
        J,
        g,
        v,
        k,
        S,
        C,
        I,
        T
      );
    }
  }, U = (h, g, v, k, S, C, I) => {
    const T = g.el = h.el;
    let { patchFlag: P, dynamicChildren: R, dirs: J } = g;
    P |= h.patchFlag & 16;
    const L = h.props || fe, q = g.props || fe;
    let Q;
    if (v && Nt(v, !1), (Q = q.onVnodeBeforeUpdate) && tt(Q, v, g, h), J && It(g, h, v, "beforeUpdate"), v && Nt(v, !0), (L.innerHTML && q.innerHTML == null || L.textContent && q.textContent == null) && u(T, ""), R ? ne(
      h.dynamicChildren,
      R,
      T,
      v,
      k,
      ks(g, S),
      C
    ) : I || ee(
      h,
      g,
      T,
      null,
      v,
      k,
      ks(g, S),
      C,
      !1
    ), P > 0) {
      if (P & 16)
        ge(T, L, q, v, S);
      else if (P & 2 && L.class !== q.class && o(T, "class", null, q.class, S), P & 4 && o(T, "style", L.style, q.style, S), P & 8) {
        const re = g.dynamicProps;
        for (let he = 0; he < re.length; he++) {
          const ue = re[he], De = L[ue], je = q[ue];
          (je !== De || ue === "value") && o(T, ue, De, je, S, v);
        }
      }
      P & 1 && h.children !== g.children && u(T, g.children);
    } else !I && R == null && ge(T, L, q, v, S);
    ((Q = q.onVnodeUpdated) || J) && Te(() => {
      Q && tt(Q, v, g, h), J && It(g, h, v, "updated");
    }, k);
  }, ne = (h, g, v, k, S, C, I) => {
    for (let T = 0; T < g.length; T++) {
      const P = h[T], R = g[T], J = (
        // oldVNode may be an errored async setup() component inside Suspense
        // which will not have a mounted element
        P.el && // - In the case of a Fragment, we need to provide the actual parent
        // of the Fragment itself so it can move its children.
        (P.type === K || // - In the case of different nodes, there is going to be a replacement
        // which also requires the correct parent container
        !ln(P, R) || // - In the case of a component, it could contain anything.
        P.shapeFlag & 198) ? f(P.el) : (
          // In other cases, the parent container is not actually used so we
          // just pass the block element here to avoid a DOM parentNode call.
          v
        )
      );
      y(
        P,
        R,
        J,
        null,
        k,
        S,
        C,
        I,
        !0
      );
    }
  }, ge = (h, g, v, k, S) => {
    if (g !== v) {
      if (g !== fe)
        for (const C in g)
          !un(C) && !(C in v) && o(
            h,
            C,
            g[C],
            null,
            S,
            k
          );
      for (const C in v) {
        if (un(C)) continue;
        const I = v[C], T = g[C];
        I !== T && C !== "value" && o(h, C, T, I, S, k);
      }
      "value" in v && o(h, "value", g.value, v.value, S);
    }
  }, we = (h, g, v, k, S, C, I, T, P) => {
    const R = g.el = h ? h.el : l(""), J = g.anchor = h ? h.anchor : l("");
    let { patchFlag: L, dynamicChildren: q, slotScopeIds: Q } = g;
    Q && (T = T ? T.concat(Q) : Q), h == null ? (s(R, v, k), s(J, v, k), F(
      // #10007
      // such fragment like `<></>` will be compiled into
      // a fragment which doesn't have a children.
      // In this case fallback to an empty array
      g.children || [],
      v,
      J,
      S,
      C,
      I,
      T,
      P
    )) : L > 0 && L & 64 && q && // #2715 the previous fragment could've been a BAILed one as a result
    // of renderSlot() with no valid children
    h.dynamicChildren && h.dynamicChildren.length === q.length ? (ne(
      h.dynamicChildren,
      q,
      v,
      S,
      C,
      I,
      T
    ), // #2080 if the stable fragment has a key, it's a <template v-for> that may
    //  get moved around. Make sure all root level vnodes inherit el.
    // #2134 or if it's a component root, it may also get moved around
    // as the component is being moved.
    (g.key != null || S && g === S.subTree) && ar(
      h,
      g,
      !0
      /* shallow */
    )) : ee(
      h,
      g,
      v,
      J,
      S,
      C,
      I,
      T,
      P
    );
  }, ke = (h, g, v, k, S, C, I, T, P) => {
    g.slotScopeIds = T, h == null ? g.shapeFlag & 512 ? S.ctx.activate(
      g,
      v,
      k,
      I,
      P
    ) : at(
      g,
      v,
      k,
      S,
      C,
      I,
      P
    ) : Ge(h, g, P);
  }, at = (h, g, v, k, S, C, I) => {
    const T = h.component = Ka(
      h,
      k,
      S
    );
    if (ci(h) && (T.ctx.renderer = W), Ga(T, !1, I), T.asyncDep) {
      if (S && S.registerDep(T, Z, I), !h.el) {
        const P = T.subTree = _e(_t);
        $(null, P, g, v), h.placeholder = P.el;
      }
    } else
      Z(
        T,
        h,
        g,
        v,
        S,
        C,
        I
      );
  }, Ge = (h, g, v) => {
    const k = g.component = h.component;
    if (Ea(h, g, v))
      if (k.asyncDep && !k.asyncResolved) {
        G(k, g, v);
        return;
      } else
        k.next = g, k.update();
    else
      g.el = h.el, k.vnode = g;
  }, Z = (h, g, v, k, S, C, I) => {
    const T = () => {
      if (h.isMounted) {
        let { next: L, bu: q, u: Q, parent: re, vnode: he } = h;
        {
          const Ze = Si(h);
          if (Ze) {
            L && (L.el = he.el, G(h, L, I)), Ze.asyncDep.then(() => {
              h.isUnmounted || T();
            });
            return;
          }
        }
        let ue = L, De;
        Nt(h, !1), L ? (L.el = he.el, G(h, L, I)) : L = he, q && Mn(q), (De = L.props && L.props.onVnodeBeforeUpdate) && tt(De, re, L, he), Nt(h, !0);
        const je = Pr(h), Xe = h.subTree;
        h.subTree = je, y(
          Xe,
          je,
          // parent may have changed if it's in a teleport
          f(Xe.el),
          // anchor may have changed if it's in a fragment
          x(Xe),
          h,
          S,
          C
        ), L.el = je.el, ue === null && Sa(h, je.el), Q && Te(Q, S), (De = L.props && L.props.onVnodeUpdated) && Te(
          () => tt(De, re, L, he),
          S
        );
      } else {
        let L;
        const { el: q, props: Q } = g, { bm: re, m: he, parent: ue, root: De, type: je } = h, Xe = Jt(g);
        Nt(h, !1), re && Mn(re), !Xe && (L = Q && Q.onVnodeBeforeMount) && tt(L, ue, g), Nt(h, !0);
        {
          De.ce && // @ts-expect-error _def is private
          De.ce._def.shadowRoot !== !1 && De.ce._injectChildStyle(je);
          const Ze = h.subTree = Pr(h);
          y(
            null,
            Ze,
            v,
            k,
            h,
            S,
            C
          ), g.el = Ze.el;
        }
        if (he && Te(he, S), !Xe && (L = Q && Q.onVnodeMounted)) {
          const Ze = g;
          Te(
            () => tt(L, ue, Ze),
            S
          );
        }
        (g.shapeFlag & 256 || ue && Jt(ue.vnode) && ue.vnode.shapeFlag & 256) && h.a && Te(h.a, S), h.isMounted = !0, g = v = k = null;
      }
    };
    h.scope.on();
    const P = h.effect = new Oo(T);
    h.scope.off();
    const R = h.update = P.run.bind(P), J = h.job = P.runIfDirty.bind(P);
    J.i = h, J.id = h.uid, P.scheduler = () => rr(J), Nt(h, !0), R();
  }, G = (h, g, v) => {
    g.component = h;
    const k = h.vnode.props;
    h.vnode = g, h.next = null, Ra(h, g.props, k, v), Oa(h, g.children, v), mt(), yr(h), vt();
  }, ee = (h, g, v, k, S, C, I, T, P = !1) => {
    const R = h && h.children, J = h ? h.shapeFlag : 0, L = g.children, { patchFlag: q, shapeFlag: Q } = g;
    if (q > 0) {
      if (q & 128) {
        $e(
          R,
          L,
          v,
          k,
          S,
          C,
          I,
          T,
          P
        );
        return;
      } else if (q & 256) {
        Ne(
          R,
          L,
          v,
          k,
          S,
          C,
          I,
          T,
          P
        );
        return;
      }
    }
    Q & 8 ? (J & 16 && He(R, S, C), L !== R && u(v, L)) : J & 16 ? Q & 16 ? $e(
      R,
      L,
      v,
      k,
      S,
      C,
      I,
      T,
      P
    ) : He(R, S, C, !0) : (J & 8 && u(v, ""), Q & 16 && F(
      L,
      v,
      k,
      S,
      C,
      I,
      T,
      P
    ));
  }, Ne = (h, g, v, k, S, C, I, T, P) => {
    h = h || Wt, g = g || Wt;
    const R = h.length, J = g.length, L = Math.min(R, J);
    let q;
    for (q = 0; q < L; q++) {
      const Q = g[q] = P ? Et(g[q]) : rt(g[q]);
      y(
        h[q],
        Q,
        v,
        null,
        S,
        C,
        I,
        T,
        P
      );
    }
    R > J ? He(
      h,
      S,
      C,
      !0,
      !1,
      L
    ) : F(
      g,
      v,
      k,
      S,
      C,
      I,
      T,
      P,
      L
    );
  }, $e = (h, g, v, k, S, C, I, T, P) => {
    let R = 0;
    const J = g.length;
    let L = h.length - 1, q = J - 1;
    for (; R <= L && R <= q; ) {
      const Q = h[R], re = g[R] = P ? Et(g[R]) : rt(g[R]);
      if (ln(Q, re))
        y(
          Q,
          re,
          v,
          null,
          S,
          C,
          I,
          T,
          P
        );
      else
        break;
      R++;
    }
    for (; R <= L && R <= q; ) {
      const Q = h[L], re = g[q] = P ? Et(g[q]) : rt(g[q]);
      if (ln(Q, re))
        y(
          Q,
          re,
          v,
          null,
          S,
          C,
          I,
          T,
          P
        );
      else
        break;
      L--, q--;
    }
    if (R > L) {
      if (R <= q) {
        const Q = q + 1, re = Q < J ? g[Q].el : k;
        for (; R <= q; )
          y(
            null,
            g[R] = P ? Et(g[R]) : rt(g[R]),
            v,
            re,
            S,
            C,
            I,
            T,
            P
          ), R++;
      }
    } else if (R > q)
      for (; R <= L; )
        Me(h[R], S, C, !0), R++;
    else {
      const Q = R, re = R, he = /* @__PURE__ */ new Map();
      for (R = re; R <= q; R++) {
        const Fe = g[R] = P ? Et(g[R]) : rt(g[R]);
        Fe.key != null && he.set(Fe.key, R);
      }
      let ue, De = 0;
      const je = q - re + 1;
      let Xe = !1, Ze = 0;
      const rn = new Array(je);
      for (R = 0; R < je; R++) rn[R] = 0;
      for (R = Q; R <= L; R++) {
        const Fe = h[R];
        if (De >= je) {
          Me(Fe, S, C, !0);
          continue;
        }
        let et;
        if (Fe.key != null)
          et = he.get(Fe.key);
        else
          for (ue = re; ue <= q; ue++)
            if (rn[ue - re] === 0 && ln(Fe, g[ue])) {
              et = ue;
              break;
            }
        et === void 0 ? Me(Fe, S, C, !0) : (rn[et - re] = R + 1, et >= Ze ? Ze = et : Xe = !0, y(
          Fe,
          g[et],
          v,
          null,
          S,
          C,
          I,
          T,
          P
        ), De++);
      }
      const hr = Xe ? Da(rn) : Wt;
      for (ue = hr.length - 1, R = je - 1; R >= 0; R--) {
        const Fe = re + R, et = g[Fe], pr = g[Fe + 1], gr = Fe + 1 < J ? (
          // #13559, #14173 fallback to el placeholder for unresolved async component
          pr.el || Ai(pr)
        ) : k;
        rn[R] === 0 ? y(
          null,
          et,
          v,
          gr,
          S,
          C,
          I,
          T,
          P
        ) : Xe && (ue < 0 || R !== hr[ue] ? Ve(et, v, gr, 2) : ue--);
      }
    }
  }, Ve = (h, g, v, k, S = null) => {
    const { el: C, type: I, transition: T, children: P, shapeFlag: R } = h;
    if (R & 6) {
      Ve(h.component.subTree, g, v, k);
      return;
    }
    if (R & 128) {
      h.suspense.move(g, v, k);
      return;
    }
    if (R & 64) {
      I.move(h, g, v, W);
      return;
    }
    if (I === K) {
      s(C, g, v);
      for (let L = 0; L < P.length; L++)
        Ve(P[L], g, v, k);
      s(h.anchor, g, v);
      return;
    }
    if (I === Fn) {
      V(h, g, v);
      return;
    }
    if (k !== 2 && R & 1 && T)
      if (k === 0)
        T.beforeEnter(C), s(C, g, v), Te(() => T.enter(C), S);
      else {
        const { leave: L, delayLeave: q, afterLeave: Q } = T, re = () => {
          h.ctx.isUnmounted ? r(C) : s(C, g, v);
        }, he = () => {
          C._isLeaving && C[Xl](
            !0
            /* cancelled */
          ), L(C, () => {
            re(), Q && Q();
          });
        };
        q ? q(C, re, he) : he();
      }
    else
      s(C, g, v);
  }, Me = (h, g, v, k = !1, S = !1) => {
    const {
      type: C,
      props: I,
      ref: T,
      children: P,
      dynamicChildren: R,
      shapeFlag: J,
      patchFlag: L,
      dirs: q,
      cacheIndex: Q
    } = h;
    if (L === -2 && (S = !1), T != null && (mt(), pn(T, null, v, h, !0), vt()), Q != null && (g.renderCache[Q] = void 0), J & 256) {
      g.ctx.deactivate(h);
      return;
    }
    const re = J & 1 && q, he = !Jt(h);
    let ue;
    if (he && (ue = I && I.onVnodeBeforeUnmount) && tt(ue, g, h), J & 6)
      Ot(h.component, v, k);
    else {
      if (J & 128) {
        h.suspense.unmount(v, k);
        return;
      }
      re && It(h, null, g, "beforeUnmount"), J & 64 ? h.type.remove(
        h,
        g,
        v,
        W,
        k
      ) : R && // #5154
      // when v-once is used inside a block, setBlockTracking(-1) marks the
      // parent block with hasOnce: true
      // so that it doesn't take the fast path during unmount - otherwise
      // components nested in v-once are never unmounted.
      !R.hasOnce && // #1153: fast path should not be taken for non-stable (v-for) fragments
      (C !== K || L > 0 && L & 64) ? He(
        R,
        g,
        v,
        !1,
        !0
      ) : (C === K && L & 384 || !S && J & 16) && He(P, g, v), k && Bt(h);
    }
    (he && (ue = I && I.onVnodeUnmounted) || re) && Te(() => {
      ue && tt(ue, g, h), re && It(h, null, g, "unmounted");
    }, v);
  }, Bt = (h) => {
    const { type: g, el: v, anchor: k, transition: S } = h;
    if (g === K) {
      Vt(v, k);
      return;
    }
    if (g === Fn) {
      M(h);
      return;
    }
    const C = () => {
      r(v), S && !S.persisted && S.afterLeave && S.afterLeave();
    };
    if (h.shapeFlag & 1 && S && !S.persisted) {
      const { leave: I, delayLeave: T } = S, P = () => I(v, C);
      T ? T(h.el, C, P) : P();
    } else
      C();
  }, Vt = (h, g) => {
    let v;
    for (; h !== g; )
      v = p(h), r(h), h = v;
    r(g);
  }, Ot = (h, g, v) => {
    const { bum: k, scope: S, job: C, subTree: I, um: T, m: P, a: R } = h;
    Ir(P), Ir(R), k && Mn(k), S.stop(), C && (C.flags |= 8, Me(I, h, g, v)), T && Te(T, g), Te(() => {
      h.isUnmounted = !0;
    }, g);
  }, He = (h, g, v, k = !1, S = !1, C = 0) => {
    for (let I = C; I < h.length; I++)
      Me(h[I], g, v, k, S);
  }, x = (h) => {
    if (h.shapeFlag & 6)
      return x(h.component.subTree);
    if (h.shapeFlag & 128)
      return h.suspense.next();
    const g = p(h.anchor || h.el), v = g && g[ri];
    return v ? p(v) : g;
  };
  let H = !1;
  const D = (h, g, v) => {
    let k;
    h == null ? g._vnode && (Me(g._vnode, null, null, !0), k = g._vnode.component) : y(
      g._vnode || null,
      h,
      g,
      null,
      null,
      null,
      v
    ), g._vnode = h, H || (H = !0, yr(k), Xo(), H = !1);
  }, W = {
    p: y,
    um: Me,
    m: Ve,
    r: Bt,
    mt: at,
    mc: F,
    pc: ee,
    pbc: ne,
    n: x,
    o: e
  };
  return {
    render: D,
    hydrate: void 0,
    createApp: _a(D)
  };
}
function ks({ type: e, props: t }, n) {
  return n === "svg" && e === "foreignObject" || n === "mathml" && e === "annotation-xml" && t && t.encoding && t.encoding.includes("html") ? void 0 : n;
}
function Nt({ effect: e, job: t }, n) {
  n ? (e.flags |= 32, t.flags |= 4) : (e.flags &= -33, t.flags &= -5);
}
function Ma(e, t) {
  return (!e || e && !e.pendingBranch) && t && !t.persisted;
}
function ar(e, t, n = !1) {
  const s = e.children, r = t.children;
  if (z(s) && z(r))
    for (let o = 0; o < s.length; o++) {
      const i = s[o];
      let l = r[o];
      l.shapeFlag & 1 && !l.dynamicChildren && ((l.patchFlag <= 0 || l.patchFlag === 32) && (l = r[o] = Et(r[o]), l.el = i.el), !n && l.patchFlag !== -2 && ar(i, l)), l.type === fs && (l.patchFlag !== -1 ? l.el = i.el : l.__elIndex = o + // take fragment start anchor into account
      (e.type === K ? 1 : 0)), l.type === _t && !l.el && (l.el = i.el);
    }
}
function Da(e) {
  const t = e.slice(), n = [0];
  let s, r, o, i, l;
  const c = e.length;
  for (s = 0; s < c; s++) {
    const d = e[s];
    if (d !== 0) {
      if (r = n[n.length - 1], e[r] < d) {
        t[s] = r, n.push(s);
        continue;
      }
      for (o = 0, i = n.length - 1; o < i; )
        l = o + i >> 1, e[n[l]] < d ? o = l + 1 : i = l;
      d < e[n[o]] && (o > 0 && (t[s] = n[o - 1]), n[o] = s);
    }
  }
  for (o = n.length, i = n[o - 1]; o-- > 0; )
    n[o] = i, i = t[i];
  return n;
}
function Si(e) {
  const t = e.subTree.component;
  if (t)
    return t.asyncDep && !t.asyncResolved ? t : Si(t);
}
function Ir(e) {
  if (e)
    for (let t = 0; t < e.length; t++)
      e[t].flags |= 8;
}
function Ai(e) {
  if (e.placeholder)
    return e.placeholder;
  const t = e.component;
  return t ? Ai(t.subTree) : null;
}
const Ri = (e) => e.__isSuspense;
function ja(e, t) {
  t && t.pendingBranch ? z(e) ? t.effects.push(...e) : t.effects.push(e) : Kl(e);
}
const K = /* @__PURE__ */ Symbol.for("v-fgt"), fs = /* @__PURE__ */ Symbol.for("v-txt"), _t = /* @__PURE__ */ Symbol.for("v-cmt"), Fn = /* @__PURE__ */ Symbol.for("v-stc"), mn = [];
let Le = null;
function b(e = !1) {
  mn.push(Le = e ? null : []);
}
function Fa() {
  mn.pop(), Le = mn[mn.length - 1] || null;
}
let kn = 1;
function zn(e, t = !1) {
  kn += e, e < 0 && Le && t && (Le.hasOnce = !0);
}
function $i(e) {
  return e.dynamicChildren = kn > 0 ? Le || Wt : null, Fa(), kn > 0 && Le && Le.push(e), e;
}
function _(e, t, n, s, r, o) {
  return $i(
    a(
      e,
      t,
      n,
      s,
      r,
      o,
      !0
    )
  );
}
function Cn(e, t, n, s, r) {
  return $i(
    _e(
      e,
      t,
      n,
      s,
      r,
      !0
    )
  );
}
function xn(e) {
  return e ? e.__v_isVNode === !0 : !1;
}
function ln(e, t) {
  return e.type === t.type && e.key === t.key;
}
const Pi = ({ key: e }) => e ?? null, Ln = ({
  ref: e,
  ref_key: t,
  ref_for: n
}) => (typeof e == "number" && (e = "" + e), e != null ? be(e) || /* @__PURE__ */ ve(e) || X(e) ? { i: xe, r: e, k: t, f: !!n } : e : null);
function a(e, t = null, n = null, s = 0, r = null, o = e === K ? 0 : 1, i = !1, l = !1) {
  const c = {
    __v_isVNode: !0,
    __v_skip: !0,
    type: e,
    props: t,
    key: t && Pi(t),
    ref: t && Ln(t),
    scopeId: ei,
    slotScopeIds: null,
    children: n,
    component: null,
    suspense: null,
    ssContent: null,
    ssFallback: null,
    dirs: null,
    transition: null,
    el: null,
    anchor: null,
    target: null,
    targetStart: null,
    targetAnchor: null,
    staticCount: 0,
    shapeFlag: o,
    patchFlag: s,
    dynamicProps: r,
    dynamicChildren: null,
    appContext: null,
    ctx: xe
  };
  return l ? (cr(c, n), o & 128 && e.normalize(c)) : n && (c.shapeFlag |= be(n) ? 8 : 16), kn > 0 && // avoid a block node from tracking itself
  !i && // has current parent block
  Le && // presence of a patch flag indicates this node needs patching on updates.
  // component nodes also should always be patched, because even if the
  // component doesn't need to update, it needs to persist the instance on to
  // the next vnode so that it can be properly unmounted later.
  (c.patchFlag > 0 || o & 6) && // the EVENTS flag is only for hydration and if it is the only flag, the
  // vnode should not be considered dynamic due to handler caching.
  c.patchFlag !== 32 && Le.push(c), c;
}
const _e = La;
function La(e, t = null, n = null, s = 0, r = null, o = !1) {
  if ((!e || e === di) && (e = _t), xn(e)) {
    const l = Qt(
      e,
      t,
      !0
      /* mergeRef: true */
    );
    return n && cr(l, n), kn > 0 && !o && Le && (l.shapeFlag & 6 ? Le[Le.indexOf(e)] = l : Le.push(l)), l.patchFlag = -2, l;
  }
  if (Ya(e) && (e = e.__vccOpts), t) {
    t = Ba(t);
    let { class: l, style: c } = t;
    l && !be(l) && (t.class = os(l)), de(c) && (/* @__PURE__ */ ls(c) && !z(c) && (c = Ee({}, c)), t.style = rs(c));
  }
  const i = be(e) ? 1 : Ri(e) ? 128 : Jl(e) ? 64 : de(e) ? 4 : X(e) ? 2 : 0;
  return a(
    e,
    t,
    n,
    s,
    r,
    i,
    o,
    !0
  );
}
function Ba(e) {
  return e ? /* @__PURE__ */ ls(e) || yi(e) ? Ee({}, e) : e : null;
}
function Qt(e, t, n = !1, s = !1) {
  const { props: r, ref: o, patchFlag: i, children: l, transition: c } = e, d = t ? Va(r || {}, t) : r, u = {
    __v_isVNode: !0,
    __v_skip: !0,
    type: e.type,
    props: d,
    key: d && Pi(d),
    ref: t && t.ref ? (
      // #2078 in the case of <component :is="vnode" ref="extra"/>
      // if the vnode itself already has a ref, cloneVNode will need to merge
      // the refs so the single vnode can be set on multiple refs
      n && o ? z(o) ? o.concat(Ln(t)) : [o, Ln(t)] : Ln(t)
    ) : o,
    scopeId: e.scopeId,
    slotScopeIds: e.slotScopeIds,
    children: l,
    target: e.target,
    targetStart: e.targetStart,
    targetAnchor: e.targetAnchor,
    staticCount: e.staticCount,
    shapeFlag: e.shapeFlag,
    // if the vnode is cloned with extra props, we can no longer assume its
    // existing patch flag to be reliable and need to add the FULL_PROPS flag.
    // note: preserve flag for fragments since they use the flag for children
    // fast paths only.
    patchFlag: t && e.type !== K ? i === -1 ? 16 : i | 16 : i,
    dynamicProps: e.dynamicProps,
    dynamicChildren: e.dynamicChildren,
    appContext: e.appContext,
    dirs: e.dirs,
    transition: c,
    // These should technically only be non-null on mounted VNodes. However,
    // they *should* be copied for kept-alive vnodes. So we just always copy
    // them since them being non-null during a mount doesn't affect the logic as
    // they will simply be overwritten.
    component: e.component,
    suspense: e.suspense,
    ssContent: e.ssContent && Qt(e.ssContent),
    ssFallback: e.ssFallback && Qt(e.ssFallback),
    placeholder: e.placeholder,
    el: e.el,
    anchor: e.anchor,
    ctx: e.ctx,
    ce: e.ce
  };
  return c && s && or(
    u,
    c.clone(u)
  ), u;
}
function qe(e = " ", t = 0) {
  return _e(fs, null, e, t);
}
function Jn(e, t) {
  const n = _e(Fn, null, e);
  return n.staticCount = t, n;
}
function te(e = "", t = !1) {
  return t ? (b(), Cn(_t, null, e)) : _e(_t, null, e);
}
function rt(e) {
  return e == null || typeof e == "boolean" ? _e(_t) : z(e) ? _e(
    K,
    null,
    // #3666, avoid reference pollution when reusing vnode
    e.slice()
  ) : xn(e) ? Et(e) : _e(fs, null, String(e));
}
function Et(e) {
  return e.el === null && e.patchFlag !== -1 || e.memo ? e : Qt(e);
}
function cr(e, t) {
  let n = 0;
  const { shapeFlag: s } = e;
  if (t == null)
    t = null;
  else if (z(t))
    n = 16;
  else if (typeof t == "object")
    if (s & 65) {
      const r = t.default;
      r && (r._c && (r._d = !1), cr(e, r()), r._c && (r._d = !0));
      return;
    } else {
      n = 32;
      const r = t._;
      !r && !yi(t) ? t._ctx = xe : r === 3 && xe && (xe.slots._ === 1 ? t._ = 1 : (t._ = 2, e.patchFlag |= 1024));
    }
  else X(t) ? (t = { default: t, _ctx: xe }, n = 32) : (t = String(t), s & 64 ? (n = 16, t = [qe(t)]) : n = 8);
  e.children = t, e.shapeFlag |= n;
}
function Va(...e) {
  const t = {};
  for (let n = 0; n < e.length; n++) {
    const s = e[n];
    for (const r in s)
      if (r === "class")
        t.class !== s.class && (t.class = os([t.class, s.class]));
      else if (r === "style")
        t.style = rs([t.style, s.style]);
      else if (Xn(r)) {
        const o = t[r], i = s[r];
        i && o !== i && !(z(o) && o.includes(i)) && (t[r] = o ? [].concat(o, i) : i);
      } else r !== "" && (t[r] = s[r]);
  }
  return t;
}
function tt(e, t, n, s = null) {
  lt(e, t, 7, [
    n,
    s
  ]);
}
const Ha = mi();
let Ua = 0;
function Ka(e, t, n) {
  const s = e.type, r = (t ? t.appContext : e.appContext) || Ha, o = {
    uid: Ua++,
    vnode: e,
    type: s,
    parent: t,
    appContext: r,
    root: null,
    // to be immediately set
    next: null,
    subTree: null,
    // will be set synchronously right after creation
    effect: null,
    update: null,
    // will be set synchronously right after creation
    job: null,
    scope: new $o(
      !0
      /* detached */
    ),
    render: null,
    proxy: null,
    exposed: null,
    exposeProxy: null,
    withProxy: null,
    provides: t ? t.provides : Object.create(r.provides),
    ids: t ? t.ids : ["", 0, 0],
    accessCache: null,
    renderCache: [],
    // local resolved assets
    components: null,
    directives: null,
    // resolved props and emits options
    propsOptions: ki(s, r),
    emitsOptions: vi(s, r),
    // emit
    emit: null,
    // to be set immediately
    emitted: null,
    // props default value
    propsDefaults: fe,
    // inheritAttrs
    inheritAttrs: s.inheritAttrs,
    // state
    ctx: fe,
    data: fe,
    props: fe,
    attrs: fe,
    slots: fe,
    refs: fe,
    setupState: fe,
    setupContext: null,
    // suspense related
    suspense: n,
    suspenseId: n ? n.pendingId : 0,
    asyncDep: null,
    asyncResolved: !1,
    // lifecycle hooks
    // not using enums here because it results in computed properties
    isMounted: !1,
    isUnmounted: !1,
    isDeactivated: !1,
    bc: null,
    c: null,
    bm: null,
    m: null,
    bu: null,
    u: null,
    um: null,
    bum: null,
    da: null,
    a: null,
    rtg: null,
    rtc: null,
    ec: null,
    sp: null
  };
  return o.ctx = { _: o }, o.root = t ? t.root : o, o.emit = wa.bind(null, o), e.ce && e.ce(o), o;
}
let Re = null;
const Ti = () => Re || xe;
let Yn, Ls;
{
  const e = ss(), t = (n, s) => {
    let r;
    return (r = e[n]) || (r = e[n] = []), r.push(s), (o) => {
      r.length > 1 ? r.forEach((i) => i(o)) : r[0](o);
    };
  };
  Yn = t(
    "__VUE_INSTANCE_SETTERS__",
    (n) => Re = n
  ), Ls = t(
    "__VUE_SSR_SETTERS__",
    (n) => En = n
  );
}
const $n = (e) => {
  const t = Re;
  return Yn(e), e.scope.on(), () => {
    e.scope.off(), Yn(t);
  };
}, Nr = () => {
  Re && Re.scope.off(), Yn(null);
};
function Oi(e) {
  return e.vnode.shapeFlag & 4;
}
let En = !1;
function Ga(e, t = !1, n = !1) {
  t && Ls(t);
  const { props: s, children: r } = e.vnode, o = Oi(e);
  Aa(e, s, o, t), Ta(e, r, n || t);
  const i = o ? Wa(e, t) : void 0;
  return t && Ls(!1), i;
}
function Wa(e, t) {
  const n = e.type;
  e.accessCache = /* @__PURE__ */ Object.create(null), e.proxy = new Proxy(e.ctx, da);
  const { setup: s } = n;
  if (s) {
    mt();
    const r = e.setupContext = s.length > 1 ? za(e) : null, o = $n(e), i = Rn(
      s,
      e,
      0,
      [
        e.props,
        r
      ]
    ), l = ko(i);
    if (vt(), o(), (l || e.sp) && !Jt(e) && ai(e), l) {
      if (i.then(Nr, Nr), t)
        return i.then((c) => {
          Mr(e, c);
        }).catch((c) => {
          as(c, e, 0);
        });
      e.asyncDep = i;
    } else
      Mr(e, i);
  } else
    Ii(e);
}
function Mr(e, t, n) {
  X(t) ? e.type.__ssrInlineRender ? e.ssrRender = t : e.render = t : de(t) && (e.setupState = Jo(t)), Ii(e);
}
function Ii(e, t, n) {
  const s = e.type;
  e.render || (e.render = s.render || ot);
  {
    const r = $n(e);
    mt();
    try {
      ha(e);
    } finally {
      vt(), r();
    }
  }
}
const qa = {
  get(e, t) {
    return Ae(e, "get", ""), e[t];
  }
};
function za(e) {
  const t = (n) => {
    e.exposed = n || {};
  };
  return {
    attrs: new Proxy(e.attrs, qa),
    slots: e.slots,
    emit: e.emit,
    expose: t
  };
}
function ds(e) {
  return e.exposed ? e.exposeProxy || (e.exposeProxy = new Proxy(Jo(sr(e.exposed)), {
    get(t, n) {
      if (n in t)
        return t[n];
      if (n in gn)
        return gn[n](e);
    },
    has(t, n) {
      return n in t || n in gn;
    }
  })) : e.proxy;
}
function Ja(e, t = !0) {
  return X(e) ? e.displayName || e.name : e.name || t && e.__name;
}
function Ya(e) {
  return X(e) && "__vccOpts" in e;
}
const Ce = (e, t) => /* @__PURE__ */ Ll(e, t, En);
function Ni(e, t, n) {
  try {
    zn(-1);
    const s = arguments.length;
    return s === 2 ? de(t) && !z(t) ? xn(t) ? _e(e, null, [t]) : _e(e, t) : _e(e, null, t) : (s > 3 ? n = Array.prototype.slice.call(arguments, 2) : s === 3 && xn(n) && (n = [n]), _e(e, t, n));
  } finally {
    zn(1);
  }
}
const Qa = "3.5.27";
let Bs;
const Dr = typeof window < "u" && window.trustedTypes;
if (Dr)
  try {
    Bs = /* @__PURE__ */ Dr.createPolicy("vue", {
      createHTML: (e) => e
    });
  } catch {
  }
const Mi = Bs ? (e) => Bs.createHTML(e) : (e) => e, Xa = "http://www.w3.org/2000/svg", Za = "http://www.w3.org/1998/Math/MathML", ft = typeof document < "u" ? document : null, jr = ft && /* @__PURE__ */ ft.createElement("template"), ec = {
  insert: (e, t, n) => {
    t.insertBefore(e, n || null);
  },
  remove: (e) => {
    const t = e.parentNode;
    t && t.removeChild(e);
  },
  createElement: (e, t, n, s) => {
    const r = t === "svg" ? ft.createElementNS(Xa, e) : t === "mathml" ? ft.createElementNS(Za, e) : n ? ft.createElement(e, { is: n }) : ft.createElement(e);
    return e === "select" && s && s.multiple != null && r.setAttribute("multiple", s.multiple), r;
  },
  createText: (e) => ft.createTextNode(e),
  createComment: (e) => ft.createComment(e),
  setText: (e, t) => {
    e.nodeValue = t;
  },
  setElementText: (e, t) => {
    e.textContent = t;
  },
  parentNode: (e) => e.parentNode,
  nextSibling: (e) => e.nextSibling,
  querySelector: (e) => ft.querySelector(e),
  setScopeId(e, t) {
    e.setAttribute(t, "");
  },
  // __UNSAFE__
  // Reason: innerHTML.
  // Static content here can only come from compiled templates.
  // As long as the user only uses trusted templates, this is safe.
  insertStaticContent(e, t, n, s, r, o) {
    const i = n ? n.previousSibling : t.lastChild;
    if (r && (r === o || r.nextSibling))
      for (; t.insertBefore(r.cloneNode(!0), n), !(r === o || !(r = r.nextSibling)); )
        ;
    else {
      jr.innerHTML = Mi(
        s === "svg" ? `<svg>${e}</svg>` : s === "mathml" ? `<math>${e}</math>` : e
      );
      const l = jr.content;
      if (s === "svg" || s === "mathml") {
        const c = l.firstChild;
        for (; c.firstChild; )
          l.appendChild(c.firstChild);
        l.removeChild(c);
      }
      t.insertBefore(l, n);
    }
    return [
      // first
      i ? i.nextSibling : t.firstChild,
      // last
      n ? n.previousSibling : t.lastChild
    ];
  }
}, tc = /* @__PURE__ */ Symbol("_vtc");
function nc(e, t, n) {
  const s = e[tc];
  s && (t = (t ? [t, ...s] : [...s]).join(" ")), t == null ? e.removeAttribute("class") : n ? e.setAttribute("class", t) : e.className = t;
}
const Fr = /* @__PURE__ */ Symbol("_vod"), sc = /* @__PURE__ */ Symbol("_vsh"), rc = /* @__PURE__ */ Symbol(""), oc = /(?:^|;)\s*display\s*:/;
function ic(e, t, n) {
  const s = e.style, r = be(n);
  let o = !1;
  if (n && !r) {
    if (t)
      if (be(t))
        for (const i of t.split(";")) {
          const l = i.slice(0, i.indexOf(":")).trim();
          n[l] == null && Bn(s, l, "");
        }
      else
        for (const i in t)
          n[i] == null && Bn(s, i, "");
    for (const i in n)
      i === "display" && (o = !0), Bn(s, i, n[i]);
  } else if (r) {
    if (t !== n) {
      const i = s[rc];
      i && (n += ";" + i), s.cssText = n, o = oc.test(n);
    }
  } else t && e.removeAttribute("style");
  Fr in e && (e[Fr] = o ? s.display : "", e[sc] && (s.display = "none"));
}
const Lr = /\s*!important$/;
function Bn(e, t, n) {
  if (z(n))
    n.forEach((s) => Bn(e, t, s));
  else if (n == null && (n = ""), t.startsWith("--"))
    e.setProperty(t, n);
  else {
    const s = lc(e, t);
    Lr.test(n) ? e.setProperty(
      Tt(s),
      n.replace(Lr, ""),
      "important"
    ) : e[s] = n;
  }
}
const Br = ["Webkit", "Moz", "ms"], Cs = {};
function lc(e, t) {
  const n = Cs[t];
  if (n)
    return n;
  let s = Ke(t);
  if (s !== "filter" && s in e)
    return Cs[t] = s;
  s = ts(s);
  for (let r = 0; r < Br.length; r++) {
    const o = Br[r] + s;
    if (o in e)
      return Cs[t] = o;
  }
  return t;
}
const Vr = "http://www.w3.org/1999/xlink";
function Hr(e, t, n, s, r, o = fl(t)) {
  s && t.startsWith("xlink:") ? n == null ? e.removeAttributeNS(Vr, t.slice(6, t.length)) : e.setAttributeNS(Vr, t, n) : n == null || o && !So(n) ? e.removeAttribute(t) : e.setAttribute(
    t,
    o ? "" : ze(n) ? String(n) : n
  );
}
function Ur(e, t, n, s, r) {
  if (t === "innerHTML" || t === "textContent") {
    n != null && (e[t] = t === "innerHTML" ? Mi(n) : n);
    return;
  }
  const o = e.tagName;
  if (t === "value" && o !== "PROGRESS" && // custom elements may use _value internally
  !o.includes("-")) {
    const l = o === "OPTION" ? e.getAttribute("value") || "" : e.value, c = n == null ? (
      // #11647: value should be set as empty string for null and undefined,
      // but <input type="checkbox"> should be set as 'on'.
      e.type === "checkbox" ? "on" : ""
    ) : String(n);
    (l !== c || !("_value" in e)) && (e.value = c), n == null && e.removeAttribute(t), e._value = n;
    return;
  }
  let i = !1;
  if (n === "" || n == null) {
    const l = typeof e[t];
    l === "boolean" ? n = So(n) : n == null && l === "string" ? (n = "", i = !0) : l === "number" && (n = 0, i = !0);
  }
  try {
    e[t] = n;
  } catch {
  }
  i && e.removeAttribute(r || t);
}
function pt(e, t, n, s) {
  e.addEventListener(t, n, s);
}
function ac(e, t, n, s) {
  e.removeEventListener(t, n, s);
}
const Kr = /* @__PURE__ */ Symbol("_vei");
function cc(e, t, n, s, r = null) {
  const o = e[Kr] || (e[Kr] = {}), i = o[t];
  if (s && i)
    i.value = s;
  else {
    const [l, c] = uc(t);
    if (s) {
      const d = o[t] = hc(
        s,
        r
      );
      pt(e, l, d, c);
    } else i && (ac(e, l, i, c), o[t] = void 0);
  }
}
const Gr = /(?:Once|Passive|Capture)$/;
function uc(e) {
  let t;
  if (Gr.test(e)) {
    t = {};
    let s;
    for (; s = e.match(Gr); )
      e = e.slice(0, e.length - s[0].length), t[s[0].toLowerCase()] = !0;
  }
  return [e[2] === ":" ? e.slice(3) : Tt(e.slice(2)), t];
}
let xs = 0;
const fc = /* @__PURE__ */ Promise.resolve(), dc = () => xs || (fc.then(() => xs = 0), xs = Date.now());
function hc(e, t) {
  const n = (s) => {
    if (!s._vts)
      s._vts = Date.now();
    else if (s._vts <= n.attached)
      return;
    lt(
      pc(s, n.value),
      t,
      5,
      [s]
    );
  };
  return n.value = e, n.attached = dc(), n;
}
function pc(e, t) {
  if (z(t)) {
    const n = e.stopImmediatePropagation;
    return e.stopImmediatePropagation = () => {
      n.call(e), e._stopped = !0;
    }, t.map(
      (s) => (r) => !r._stopped && s && s(r)
    );
  } else
    return t;
}
const Wr = (e) => e.charCodeAt(0) === 111 && e.charCodeAt(1) === 110 && // lowercase letter
e.charCodeAt(2) > 96 && e.charCodeAt(2) < 123, gc = (e, t, n, s, r, o) => {
  const i = r === "svg";
  t === "class" ? nc(e, s, i) : t === "style" ? ic(e, n, s) : Xn(t) ? zs(t) || cc(e, t, n, s, o) : (t[0] === "." ? (t = t.slice(1), !0) : t[0] === "^" ? (t = t.slice(1), !1) : mc(e, t, s, i)) ? (Ur(e, t, s), !e.tagName.includes("-") && (t === "value" || t === "checked" || t === "selected") && Hr(e, t, s, i, o, t !== "value")) : /* #11081 force set props for possible async custom element */ e._isVueCE && (/[A-Z]/.test(t) || !be(s)) ? Ur(e, Ke(t), s, o, t) : (t === "true-value" ? e._trueValue = s : t === "false-value" && (e._falseValue = s), Hr(e, t, s, i));
};
function mc(e, t, n, s) {
  if (s)
    return !!(t === "innerHTML" || t === "textContent" || t in e && Wr(t) && X(n));
  if (t === "spellcheck" || t === "draggable" || t === "translate" || t === "autocorrect" || t === "sandbox" && e.tagName === "IFRAME" || t === "form" || t === "list" && e.tagName === "INPUT" || t === "type" && e.tagName === "TEXTAREA")
    return !1;
  if (t === "width" || t === "height") {
    const r = e.tagName;
    if (r === "IMG" || r === "VIDEO" || r === "CANVAS" || r === "SOURCE")
      return !1;
  }
  return Wr(t) && be(n) ? !1 : t in e;
}
const Pt = (e) => {
  const t = e.props["onUpdate:modelValue"] || !1;
  return z(t) ? (n) => Mn(t, n) : t;
};
function vc(e) {
  e.target.composing = !0;
}
function qr(e) {
  const t = e.target;
  t.composing && (t.composing = !1, t.dispatchEvent(new Event("input")));
}
const Ue = /* @__PURE__ */ Symbol("_assign");
function zr(e, t, n) {
  return t && (e = e.trim()), n && (e = ns(e)), e;
}
const Qn = {
  created(e, { modifiers: { lazy: t, trim: n, number: s } }, r) {
    e[Ue] = Pt(r);
    const o = s || r.props && r.props.type === "number";
    pt(e, t ? "change" : "input", (i) => {
      i.target.composing || e[Ue](zr(e.value, n, o));
    }), (n || o) && pt(e, "change", () => {
      e.value = zr(e.value, n, o);
    }), t || (pt(e, "compositionstart", vc), pt(e, "compositionend", qr), pt(e, "change", qr));
  },
  // set value on mounted so it's after min/max for type="range"
  mounted(e, { value: t }) {
    e.value = t ?? "";
  },
  beforeUpdate(e, { value: t, oldValue: n, modifiers: { lazy: s, trim: r, number: o } }, i) {
    if (e[Ue] = Pt(i), e.composing) return;
    const l = (o || e.type === "number") && !/^0\d/.test(e.value) ? ns(e.value) : e.value, c = t ?? "";
    l !== c && (document.activeElement === e && e.type !== "range" && (s && t === n || r && e.value.trim() === c) || (e.value = c));
  }
}, bc = {
  // #4096 array checkboxes need to be deep traversed
  deep: !0,
  created(e, t, n) {
    e[Ue] = Pt(n), pt(e, "change", () => {
      const s = e._modelValue, r = Xt(e), o = e.checked, i = e[Ue];
      if (z(s)) {
        const l = Ys(s, r), c = l !== -1;
        if (o && !c)
          i(s.concat(r));
        else if (!o && c) {
          const d = [...s];
          d.splice(l, 1), i(d);
        }
      } else if (tn(s)) {
        const l = new Set(s);
        o ? l.add(r) : l.delete(r), i(l);
      } else
        i(Di(e, o));
    });
  },
  // set initial checked on mount to wait for true-value/false-value
  mounted: Jr,
  beforeUpdate(e, t, n) {
    e[Ue] = Pt(n), Jr(e, t, n);
  }
};
function Jr(e, { value: t, oldValue: n }, s) {
  e._modelValue = t;
  let r;
  if (z(t))
    r = Ys(t, s.props.value) > -1;
  else if (tn(t))
    r = t.has(s.props.value);
  else {
    if (t === n) return;
    r = Ft(t, Di(e, !0));
  }
  e.checked !== r && (e.checked = r);
}
const _c = {
  created(e, { value: t }, n) {
    e.checked = Ft(t, n.props.value), e[Ue] = Pt(n), pt(e, "change", () => {
      e[Ue](Xt(e));
    });
  },
  beforeUpdate(e, { value: t, oldValue: n }, s) {
    e[Ue] = Pt(s), t !== n && (e.checked = Ft(t, s.props.value));
  }
}, yc = {
  // <select multiple> value need to be deep traversed
  deep: !0,
  created(e, { value: t, modifiers: { number: n } }, s) {
    const r = tn(t);
    pt(e, "change", () => {
      const o = Array.prototype.filter.call(e.options, (i) => i.selected).map(
        (i) => n ? ns(Xt(i)) : Xt(i)
      );
      e[Ue](
        e.multiple ? r ? new Set(o) : o : o[0]
      ), e._assigning = !0, $t(() => {
        e._assigning = !1;
      });
    }), e[Ue] = Pt(s);
  },
  // set value in mounted & updated because <select> relies on its children
  // <option>s.
  mounted(e, { value: t }) {
    Yr(e, t);
  },
  beforeUpdate(e, t, n) {
    e[Ue] = Pt(n);
  },
  updated(e, { value: t }) {
    e._assigning || Yr(e, t);
  }
};
function Yr(e, t) {
  const n = e.multiple, s = z(t);
  if (!(n && !s && !tn(t))) {
    for (let r = 0, o = e.options.length; r < o; r++) {
      const i = e.options[r], l = Xt(i);
      if (n)
        if (s) {
          const c = typeof l;
          c === "string" || c === "number" ? i.selected = t.some((d) => String(d) === String(l)) : i.selected = Ys(t, l) > -1;
        } else
          i.selected = t.has(l);
      else if (Ft(Xt(i), t)) {
        e.selectedIndex !== r && (e.selectedIndex = r);
        return;
      }
    }
    !n && e.selectedIndex !== -1 && (e.selectedIndex = -1);
  }
}
function Xt(e) {
  return "_value" in e ? e._value : e.value;
}
function Di(e, t) {
  const n = t ? "_trueValue" : "_falseValue";
  return n in e ? e[n] : t;
}
const wc = {
  created(e, t, n) {
    Nn(e, t, n, null, "created");
  },
  mounted(e, t, n) {
    Nn(e, t, n, null, "mounted");
  },
  beforeUpdate(e, t, n, s) {
    Nn(e, t, n, s, "beforeUpdate");
  },
  updated(e, t, n, s) {
    Nn(e, t, n, s, "updated");
  }
};
function kc(e, t) {
  switch (e) {
    case "SELECT":
      return yc;
    case "TEXTAREA":
      return Qn;
    default:
      switch (t) {
        case "checkbox":
          return bc;
        case "radio":
          return _c;
        default:
          return Qn;
      }
  }
}
function Nn(e, t, n, s, r) {
  const i = kc(
    e.tagName,
    n.props && n.props.type
  )[r];
  i && i(e, t, n, s);
}
const Cc = ["ctrl", "shift", "alt", "meta"], xc = {
  stop: (e) => e.stopPropagation(),
  prevent: (e) => e.preventDefault(),
  self: (e) => e.target !== e.currentTarget,
  ctrl: (e) => !e.ctrlKey,
  shift: (e) => !e.shiftKey,
  alt: (e) => !e.altKey,
  meta: (e) => !e.metaKey,
  left: (e) => "button" in e && e.button !== 0,
  middle: (e) => "button" in e && e.button !== 1,
  right: (e) => "button" in e && e.button !== 2,
  exact: (e, t) => Cc.some((n) => e[`${n}Key`] && !t.includes(n))
}, ur = (e, t) => {
  const n = e._withMods || (e._withMods = {}), s = t.join(".");
  return n[s] || (n[s] = ((r, ...o) => {
    for (let i = 0; i < t.length; i++) {
      const l = xc[t[i]];
      if (l && l(r, t)) return;
    }
    return e(r, ...o);
  }));
}, Ec = {
  esc: "escape",
  space: " ",
  up: "arrow-up",
  left: "arrow-left",
  right: "arrow-right",
  down: "arrow-down",
  delete: "backspace"
}, Qr = (e, t) => {
  const n = e._withKeys || (e._withKeys = {}), s = t.join(".");
  return n[s] || (n[s] = ((r) => {
    if (!("key" in r))
      return;
    const o = Tt(r.key);
    if (t.some(
      (i) => i === o || Ec[i] === o
    ))
      return e(r);
  }));
}, Sc = /* @__PURE__ */ Ee({ patchProp: gc }, ec);
let Xr;
function ji() {
  return Xr || (Xr = Ia(Sc));
}
const wp = ((...e) => {
  ji().render(...e);
}), kp = ((...e) => {
  const t = ji().createApp(...e), { mount: n } = t;
  return t.mount = (s) => {
    const r = Rc(s);
    if (!r) return;
    const o = t._component;
    !X(o) && !o.render && !o.template && (o.template = r.innerHTML), r.nodeType === 1 && (r.textContent = "");
    const i = n(r, !1, Ac(r));
    return r instanceof Element && (r.removeAttribute("v-cloak"), r.setAttribute("data-v-app", "")), i;
  }, t;
});
function Ac(e) {
  if (e instanceof SVGElement)
    return "svg";
  if (typeof MathMLElement == "function" && e instanceof MathMLElement)
    return "mathml";
}
function Rc(e) {
  return be(e) ? document.querySelector(e) : e;
}
let Fi;
const hs = (e) => Fi = e, Li = (
  /* istanbul ignore next */
  /* @__PURE__ */ Symbol()
);
function Vs(e) {
  return e && typeof e == "object" && Object.prototype.toString.call(e) === "[object Object]" && typeof e.toJSON != "function";
}
var vn;
(function(e) {
  e.direct = "direct", e.patchObject = "patch object", e.patchFunction = "patch function";
})(vn || (vn = {}));
function $c() {
  const e = Po(!0), t = e.run(() => /* @__PURE__ */ oe({}));
  let n = [], s = [];
  const r = sr({
    install(o) {
      hs(r), r._a = o, o.provide(Li, r), o.config.globalProperties.$pinia = r, s.forEach((i) => n.push(i)), s = [];
    },
    use(o) {
      return this._a ? n.push(o) : s.push(o), this;
    },
    _p: n,
    // it's actually undefined here
    // @ts-expect-error
    _a: null,
    _e: e,
    _s: /* @__PURE__ */ new Map(),
    state: t
  });
  return r;
}
const Bi = () => {
};
function Zr(e, t, n, s = Bi) {
  e.add(t);
  const r = () => {
    e.delete(t) && s();
  };
  return !n && To() && hl(r), r;
}
function Ut(e, ...t) {
  e.forEach((n) => {
    n(...t);
  });
}
const Pc = (e) => e(), eo = /* @__PURE__ */ Symbol(), Es = /* @__PURE__ */ Symbol();
function Hs(e, t) {
  e instanceof Map && t instanceof Map ? t.forEach((n, s) => e.set(s, n)) : e instanceof Set && t instanceof Set && t.forEach(e.add, e);
  for (const n in t) {
    if (!t.hasOwnProperty(n))
      continue;
    const s = t[n], r = e[n];
    Vs(r) && Vs(s) && e.hasOwnProperty(n) && !/* @__PURE__ */ ve(s) && !/* @__PURE__ */ gt(s) ? e[n] = Hs(r, s) : e[n] = s;
  }
  return e;
}
const Tc = (
  /* istanbul ignore next */
  /* @__PURE__ */ Symbol()
);
function Oc(e) {
  return !Vs(e) || !Object.prototype.hasOwnProperty.call(e, Tc);
}
const { assign: kt } = Object;
function Ic(e) {
  return !!(/* @__PURE__ */ ve(e) && e.effect);
}
function Nc(e, t, n, s) {
  const { state: r, actions: o, getters: i } = t, l = n.state.value[e];
  let c;
  function d() {
    l || (n.state.value[e] = r ? r() : {});
    const u = /* @__PURE__ */ Ml(n.state.value[e]);
    return kt(u, o, Object.keys(i || {}).reduce((f, p) => (f[p] = sr(Ce(() => {
      hs(n);
      const m = n._s.get(e);
      return i[p].call(m, m);
    })), f), {}));
  }
  return c = Vi(e, d, t, n, s, !0), c;
}
function Vi(e, t, n = {}, s, r, o) {
  let i;
  const l = kt({ actions: {} }, n), c = { deep: !0 };
  let d, u, f = /* @__PURE__ */ new Set(), p = /* @__PURE__ */ new Set(), m;
  const w = s.state.value[e];
  !o && !w && (s.state.value[e] = {});
  let y;
  function E(F) {
    let U;
    d = u = !1, typeof F == "function" ? (F(s.state.value[e]), U = {
      type: vn.patchFunction,
      storeId: e,
      events: m
    }) : (Hs(s.state.value[e], F), U = {
      type: vn.patchObject,
      payload: F,
      storeId: e,
      events: m
    });
    const ne = y = /* @__PURE__ */ Symbol();
    $t().then(() => {
      y === ne && (d = !0);
    }), u = !0, Ut(f, U, s.state.value[e]);
  }
  const $ = o ? function() {
    const { state: U } = n, ne = U ? U() : {};
    this.$patch((ge) => {
      kt(ge, ne);
    });
  } : (
    /* istanbul ignore next */
    Bi
  );
  function O() {
    i.stop(), f.clear(), p.clear(), s._s.delete(e);
  }
  const V = (F, U = "") => {
    if (eo in F)
      return F[Es] = U, F;
    const ne = function() {
      hs(s);
      const ge = Array.from(arguments), we = /* @__PURE__ */ new Set(), ke = /* @__PURE__ */ new Set();
      function at(G) {
        we.add(G);
      }
      function Ge(G) {
        ke.add(G);
      }
      Ut(p, {
        args: ge,
        name: ne[Es],
        store: j,
        after: at,
        onError: Ge
      });
      let Z;
      try {
        Z = F.apply(this && this.$id === e ? this : j, ge);
      } catch (G) {
        throw Ut(ke, G), G;
      }
      return Z instanceof Promise ? Z.then((G) => (Ut(we, G), G)).catch((G) => (Ut(ke, G), Promise.reject(G))) : (Ut(we, Z), Z);
    };
    return ne[eo] = !0, ne[Es] = U, ne;
  }, M = {
    _p: s,
    // _s: scope,
    $id: e,
    $onAction: Zr.bind(null, p),
    $patch: E,
    $reset: $,
    $subscribe(F, U = {}) {
      const ne = Zr(f, F, U.detached, () => ge()), ge = i.run(() => Rt(() => s.state.value[e], (we) => {
        (U.flush === "sync" ? u : d) && F({
          storeId: e,
          type: vn.direct,
          events: m
        }, we);
      }, kt({}, c, U)));
      return ne;
    },
    $dispose: O
  }, j = /* @__PURE__ */ nn(M);
  s._s.set(e, j);
  const N = (s._a && s._a.runWithContext || Pc)(() => s._e.run(() => (i = Po()).run(() => t({ action: V }))));
  for (const F in N) {
    const U = N[F];
    if (/* @__PURE__ */ ve(U) && !Ic(U) || /* @__PURE__ */ gt(U))
      o || (w && Oc(U) && (/* @__PURE__ */ ve(U) ? U.value = w[F] : Hs(U, w[F])), s.state.value[e][F] = U);
    else if (typeof U == "function") {
      const ne = V(U, F);
      N[F] = ne, l.actions[F] = U;
    }
  }
  return kt(j, N), kt(/* @__PURE__ */ le(j), N), Object.defineProperty(j, "$state", {
    get: () => s.state.value[e],
    set: (F) => {
      E((U) => {
        kt(U, F);
      });
    }
  }), s._p.forEach((F) => {
    kt(j, i.run(() => F({
      store: j,
      app: s._a,
      pinia: s,
      options: l
    })));
  }), w && o && n.hydrate && n.hydrate(j.$state, w), d = !0, u = !0, j;
}
// @__NO_SIDE_EFFECTS__
function Hi(e, t, n) {
  let s;
  const r = typeof t == "function";
  s = r ? n : t;
  function o(i, l) {
    const c = Gl();
    return i = // in test mode, ignore the argument provided as we can always retrieve a
    // pinia instance with getActivePinia()
    i || (c ? it(Li, null) : null), i && hs(i), i = Fi, i._s.has(e) || (r ? Vi(e, t, s, i) : Nc(e, s, i)), i._s.get(e);
  }
  return o.$id = e, o;
}
const Gt = typeof document < "u";
function Ui(e) {
  return typeof e == "object" || "displayName" in e || "props" in e || "__vccOpts" in e;
}
function Mc(e) {
  return e.__esModule || e[Symbol.toStringTag] === "Module" || e.default && Ui(e.default);
}
const ae = Object.assign;
function Ss(e, t) {
  const n = {};
  for (const s in t) {
    const r = t[s];
    n[s] = Qe(r) ? r.map(e) : e(r);
  }
  return n;
}
const bn = () => {
}, Qe = Array.isArray;
function to(e, t) {
  const n = {};
  for (const s in e) n[s] = s in t ? t[s] : e[s];
  return n;
}
const Ki = /#/g, Dc = /&/g, jc = /\//g, Fc = /=/g, Lc = /\?/g, Gi = /\+/g, Bc = /%5B/g, Vc = /%5D/g, Wi = /%5E/g, Hc = /%60/g, qi = /%7B/g, Uc = /%7C/g, zi = /%7D/g, Kc = /%20/g;
function fr(e) {
  return e == null ? "" : encodeURI("" + e).replace(Uc, "|").replace(Bc, "[").replace(Vc, "]");
}
function Gc(e) {
  return fr(e).replace(qi, "{").replace(zi, "}").replace(Wi, "^");
}
function Us(e) {
  return fr(e).replace(Gi, "%2B").replace(Kc, "+").replace(Ki, "%23").replace(Dc, "%26").replace(Hc, "`").replace(qi, "{").replace(zi, "}").replace(Wi, "^");
}
function Wc(e) {
  return Us(e).replace(Fc, "%3D");
}
function qc(e) {
  return fr(e).replace(Ki, "%23").replace(Lc, "%3F");
}
function zc(e) {
  return qc(e).replace(jc, "%2F");
}
function Sn(e) {
  if (e == null) return null;
  try {
    return decodeURIComponent("" + e);
  } catch {
  }
  return "" + e;
}
const Jc = /\/$/, Yc = (e) => e.replace(Jc, "");
function As(e, t, n = "/") {
  let s, r = {}, o = "", i = "";
  const l = t.indexOf("#");
  let c = t.indexOf("?");
  return c = l >= 0 && c > l ? -1 : c, c >= 0 && (s = t.slice(0, c), o = t.slice(c, l > 0 ? l : t.length), r = e(o.slice(1))), l >= 0 && (s = s || t.slice(0, l), i = t.slice(l, t.length)), s = eu(s ?? t, n), {
    fullPath: s + o + i,
    path: s,
    query: r,
    hash: Sn(i)
  };
}
function Qc(e, t) {
  const n = t.query ? e(t.query) : "";
  return t.path + (n && "?") + n + (t.hash || "");
}
function no(e, t) {
  return !t || !e.toLowerCase().startsWith(t.toLowerCase()) ? e : e.slice(t.length) || "/";
}
function Xc(e, t, n) {
  const s = t.matched.length - 1, r = n.matched.length - 1;
  return s > -1 && s === r && Zt(t.matched[s], n.matched[r]) && Ji(t.params, n.params) && e(t.query) === e(n.query) && t.hash === n.hash;
}
function Zt(e, t) {
  return (e.aliasOf || e) === (t.aliasOf || t);
}
function Ji(e, t) {
  if (Object.keys(e).length !== Object.keys(t).length) return !1;
  for (var n in e) if (!Zc(e[n], t[n])) return !1;
  return !0;
}
function Zc(e, t) {
  return Qe(e) ? so(e, t) : Qe(t) ? so(t, e) : e?.valueOf() === t?.valueOf();
}
function so(e, t) {
  return Qe(t) ? e.length === t.length && e.every((n, s) => n === t[s]) : e.length === 1 && e[0] === t;
}
function eu(e, t) {
  if (e.startsWith("/")) return e;
  if (!e) return t;
  const n = t.split("/"), s = e.split("/"), r = s[s.length - 1];
  (r === ".." || r === ".") && s.push("");
  let o = n.length - 1, i, l;
  for (i = 0; i < s.length; i++)
    if (l = s[i], l !== ".")
      if (l === "..")
        o > 1 && o--;
      else break;
  return n.slice(0, o).join("/") + "/" + s.slice(i).join("/");
}
const wt = {
  path: "/",
  name: void 0,
  params: {},
  query: {},
  hash: "",
  fullPath: "/",
  matched: [],
  meta: {},
  redirectedFrom: void 0
};
let Ks = /* @__PURE__ */ (function(e) {
  return e.pop = "pop", e.push = "push", e;
})({}), Rs = /* @__PURE__ */ (function(e) {
  return e.back = "back", e.forward = "forward", e.unknown = "", e;
})({});
function tu(e) {
  if (!e) if (Gt) {
    const t = document.querySelector("base");
    e = t && t.getAttribute("href") || "/", e = e.replace(/^\w+:\/\/[^\/]+/, "");
  } else e = "/";
  return e[0] !== "/" && e[0] !== "#" && (e = "/" + e), Yc(e);
}
const nu = /^[^#]+#/;
function su(e, t) {
  return e.replace(nu, "#") + t;
}
function ru(e, t) {
  const n = document.documentElement.getBoundingClientRect(), s = e.getBoundingClientRect();
  return {
    behavior: t.behavior,
    left: s.left - n.left - (t.left || 0),
    top: s.top - n.top - (t.top || 0)
  };
}
const ps = () => ({
  left: window.scrollX,
  top: window.scrollY
});
function ou(e) {
  let t;
  if ("el" in e) {
    const n = e.el, s = typeof n == "string" && n.startsWith("#"), r = typeof n == "string" ? s ? document.getElementById(n.slice(1)) : document.querySelector(n) : n;
    if (!r)
      return;
    t = ru(r, e);
  } else t = e;
  "scrollBehavior" in document.documentElement.style ? window.scrollTo(t) : window.scrollTo(t.left != null ? t.left : window.scrollX, t.top != null ? t.top : window.scrollY);
}
function ro(e, t) {
  return (history.state ? history.state.position - t : -1) + e;
}
const Gs = /* @__PURE__ */ new Map();
function iu(e, t) {
  Gs.set(e, t);
}
function lu(e) {
  const t = Gs.get(e);
  return Gs.delete(e), t;
}
function au(e) {
  return typeof e == "string" || e && typeof e == "object";
}
function Yi(e) {
  return typeof e == "string" || typeof e == "symbol";
}
let me = /* @__PURE__ */ (function(e) {
  return e[e.MATCHER_NOT_FOUND = 1] = "MATCHER_NOT_FOUND", e[e.NAVIGATION_GUARD_REDIRECT = 2] = "NAVIGATION_GUARD_REDIRECT", e[e.NAVIGATION_ABORTED = 4] = "NAVIGATION_ABORTED", e[e.NAVIGATION_CANCELLED = 8] = "NAVIGATION_CANCELLED", e[e.NAVIGATION_DUPLICATED = 16] = "NAVIGATION_DUPLICATED", e;
})({});
const Qi = /* @__PURE__ */ Symbol("");
me.MATCHER_NOT_FOUND + "", me.NAVIGATION_GUARD_REDIRECT + "", me.NAVIGATION_ABORTED + "", me.NAVIGATION_CANCELLED + "", me.NAVIGATION_DUPLICATED + "";
function en(e, t) {
  return ae(/* @__PURE__ */ new Error(), {
    type: e,
    [Qi]: !0
  }, t);
}
function ut(e, t) {
  return e instanceof Error && Qi in e && (t == null || !!(e.type & t));
}
const cu = [
  "params",
  "query",
  "hash"
];
function uu(e) {
  if (typeof e == "string") return e;
  if (e.path != null) return e.path;
  const t = {};
  for (const n of cu) n in e && (t[n] = e[n]);
  return JSON.stringify(t, null, 2);
}
function fu(e) {
  const t = {};
  if (e === "" || e === "?") return t;
  const n = (e[0] === "?" ? e.slice(1) : e).split("&");
  for (let s = 0; s < n.length; ++s) {
    const r = n[s].replace(Gi, " "), o = r.indexOf("="), i = Sn(o < 0 ? r : r.slice(0, o)), l = o < 0 ? null : Sn(r.slice(o + 1));
    if (i in t) {
      let c = t[i];
      Qe(c) || (c = t[i] = [c]), c.push(l);
    } else t[i] = l;
  }
  return t;
}
function oo(e) {
  let t = "";
  for (let n in e) {
    const s = e[n];
    if (n = Wc(n), s == null) {
      s !== void 0 && (t += (t.length ? "&" : "") + n);
      continue;
    }
    (Qe(s) ? s.map((r) => r && Us(r)) : [s && Us(s)]).forEach((r) => {
      r !== void 0 && (t += (t.length ? "&" : "") + n, r != null && (t += "=" + r));
    });
  }
  return t;
}
function du(e) {
  const t = {};
  for (const n in e) {
    const s = e[n];
    s !== void 0 && (t[n] = Qe(s) ? s.map((r) => r == null ? null : "" + r) : s == null ? s : "" + s);
  }
  return t;
}
const hu = /* @__PURE__ */ Symbol(""), io = /* @__PURE__ */ Symbol(""), dr = /* @__PURE__ */ Symbol(""), Xi = /* @__PURE__ */ Symbol(""), Ws = /* @__PURE__ */ Symbol("");
function an() {
  let e = [];
  function t(s) {
    return e.push(s), () => {
      const r = e.indexOf(s);
      r > -1 && e.splice(r, 1);
    };
  }
  function n() {
    e = [];
  }
  return {
    add: t,
    list: () => e.slice(),
    reset: n
  };
}
function St(e, t, n, s, r, o = (i) => i()) {
  const i = s && (s.enterCallbacks[r] = s.enterCallbacks[r] || []);
  return () => new Promise((l, c) => {
    const d = (p) => {
      p === !1 ? c(en(me.NAVIGATION_ABORTED, {
        from: n,
        to: t
      })) : p instanceof Error ? c(p) : au(p) ? c(en(me.NAVIGATION_GUARD_REDIRECT, {
        from: t,
        to: p
      })) : (i && s.enterCallbacks[r] === i && typeof p == "function" && i.push(p), l());
    }, u = o(() => e.call(s && s.instances[r], t, n, d));
    let f = Promise.resolve(u);
    e.length < 3 && (f = f.then(d)), f.catch((p) => c(p));
  });
}
function $s(e, t, n, s, r = (o) => o()) {
  const o = [];
  for (const i of e)
    for (const l in i.components) {
      let c = i.components[l];
      if (!(t !== "beforeRouteEnter" && !i.instances[l]))
        if (Ui(c)) {
          const d = (c.__vccOpts || c)[t];
          d && o.push(St(d, n, s, i, l, r));
        } else {
          let d = c();
          o.push(() => d.then((u) => {
            if (!u) throw new Error(`Couldn't resolve component "${l}" at "${i.path}"`);
            const f = Mc(u) ? u.default : u;
            i.mods[l] = u, i.components[l] = f;
            const p = (f.__vccOpts || f)[t];
            return p && St(p, n, s, i, l, r)();
          }));
        }
    }
  return o;
}
function pu(e, t) {
  const n = [], s = [], r = [], o = Math.max(t.matched.length, e.matched.length);
  for (let i = 0; i < o; i++) {
    const l = t.matched[i];
    l && (e.matched.find((d) => Zt(d, l)) ? s.push(l) : n.push(l));
    const c = e.matched[i];
    c && (t.matched.find((d) => Zt(d, c)) || r.push(c));
  }
  return [
    n,
    s,
    r
  ];
}
let gu = () => location.protocol + "//" + location.host;
function Zi(e, t) {
  const { pathname: n, search: s, hash: r } = t, o = e.indexOf("#");
  if (o > -1) {
    let i = r.includes(e.slice(o)) ? e.slice(o).length : 1, l = r.slice(i);
    return l[0] !== "/" && (l = "/" + l), no(l, "");
  }
  return no(n, e) + s + r;
}
function mu(e, t, n, s) {
  let r = [], o = [], i = null;
  const l = ({ state: p }) => {
    const m = Zi(e, location), w = n.value, y = t.value;
    let E = 0;
    if (p) {
      if (n.value = m, t.value = p, i && i === w) {
        i = null;
        return;
      }
      E = y ? p.position - y.position : 0;
    } else s(m);
    r.forEach(($) => {
      $(n.value, w, {
        delta: E,
        type: Ks.pop,
        direction: E ? E > 0 ? Rs.forward : Rs.back : Rs.unknown
      });
    });
  };
  function c() {
    i = n.value;
  }
  function d(p) {
    r.push(p);
    const m = () => {
      const w = r.indexOf(p);
      w > -1 && r.splice(w, 1);
    };
    return o.push(m), m;
  }
  function u() {
    if (document.visibilityState === "hidden") {
      const { history: p } = window;
      if (!p.state) return;
      p.replaceState(ae({}, p.state, { scroll: ps() }), "");
    }
  }
  function f() {
    for (const p of o) p();
    o = [], window.removeEventListener("popstate", l), window.removeEventListener("pagehide", u), document.removeEventListener("visibilitychange", u);
  }
  return window.addEventListener("popstate", l), window.addEventListener("pagehide", u), document.addEventListener("visibilitychange", u), {
    pauseListeners: c,
    listen: d,
    destroy: f
  };
}
function lo(e, t, n, s = !1, r = !1) {
  return {
    back: e,
    current: t,
    forward: n,
    replaced: s,
    position: window.history.length,
    scroll: r ? ps() : null
  };
}
function vu(e) {
  const { history: t, location: n } = window, s = { value: Zi(e, n) }, r = { value: t.state };
  r.value || o(s.value, {
    back: null,
    current: s.value,
    forward: null,
    position: t.length - 1,
    replaced: !0,
    scroll: null
  }, !0);
  function o(c, d, u) {
    const f = e.indexOf("#"), p = f > -1 ? (n.host && document.querySelector("base") ? e : e.slice(f)) + c : gu() + e + c;
    try {
      t[u ? "replaceState" : "pushState"](d, "", p), r.value = d;
    } catch (m) {
      console.error(m), n[u ? "replace" : "assign"](p);
    }
  }
  function i(c, d) {
    o(c, ae({}, t.state, lo(r.value.back, c, r.value.forward, !0), d, { position: r.value.position }), !0), s.value = c;
  }
  function l(c, d) {
    const u = ae({}, r.value, t.state, {
      forward: c,
      scroll: ps()
    });
    o(u.current, u, !0), o(c, ae({}, lo(s.value, c, null), { position: u.position + 1 }, d), !1), s.value = c;
  }
  return {
    location: s,
    state: r,
    push: l,
    replace: i
  };
}
function bu(e) {
  e = tu(e);
  const t = vu(e), n = mu(e, t.state, t.location, t.replace);
  function s(o, i = !0) {
    i || n.pauseListeners(), history.go(o);
  }
  const r = ae({
    location: "",
    base: e,
    go: s,
    createHref: su.bind(null, e)
  }, t, n);
  return Object.defineProperty(r, "location", {
    enumerable: !0,
    get: () => t.location.value
  }), Object.defineProperty(r, "state", {
    enumerable: !0,
    get: () => t.state.value
  }), r;
}
function _u(e) {
  return e = location.host ? e || location.pathname + location.search : "", e.includes("#") || (e += "#"), bu(e);
}
let st = /* @__PURE__ */ (function(e) {
  return e[e.Static = 0] = "Static", e[e.Param = 1] = "Param", e[e.Group = 2] = "Group", e;
})({});
var ye = /* @__PURE__ */ (function(e) {
  return e[e.Static = 0] = "Static", e[e.Param = 1] = "Param", e[e.ParamRegExp = 2] = "ParamRegExp", e[e.ParamRegExpEnd = 3] = "ParamRegExpEnd", e[e.EscapeNext = 4] = "EscapeNext", e;
})(ye || {});
const yu = {
  type: st.Static,
  value: ""
}, wu = /[a-zA-Z0-9_]/;
function ku(e) {
  if (!e) return [[]];
  if (e === "/") return [[yu]];
  if (!e.startsWith("/")) throw new Error(`Invalid path "${e}"`);
  function t(m) {
    throw new Error(`ERR (${n})/"${d}": ${m}`);
  }
  let n = ye.Static, s = n;
  const r = [];
  let o;
  function i() {
    o && r.push(o), o = [];
  }
  let l = 0, c, d = "", u = "";
  function f() {
    d && (n === ye.Static ? o.push({
      type: st.Static,
      value: d
    }) : n === ye.Param || n === ye.ParamRegExp || n === ye.ParamRegExpEnd ? (o.length > 1 && (c === "*" || c === "+") && t(`A repeatable param (${d}) must be alone in its segment. eg: '/:ids+.`), o.push({
      type: st.Param,
      value: d,
      regexp: u,
      repeatable: c === "*" || c === "+",
      optional: c === "*" || c === "?"
    })) : t("Invalid state to consume buffer"), d = "");
  }
  function p() {
    d += c;
  }
  for (; l < e.length; ) {
    if (c = e[l++], c === "\\" && n !== ye.ParamRegExp) {
      s = n, n = ye.EscapeNext;
      continue;
    }
    switch (n) {
      case ye.Static:
        c === "/" ? (d && f(), i()) : c === ":" ? (f(), n = ye.Param) : p();
        break;
      case ye.EscapeNext:
        p(), n = s;
        break;
      case ye.Param:
        c === "(" ? n = ye.ParamRegExp : wu.test(c) ? p() : (f(), n = ye.Static, c !== "*" && c !== "?" && c !== "+" && l--);
        break;
      case ye.ParamRegExp:
        c === ")" ? u[u.length - 1] == "\\" ? u = u.slice(0, -1) + c : n = ye.ParamRegExpEnd : u += c;
        break;
      case ye.ParamRegExpEnd:
        f(), n = ye.Static, c !== "*" && c !== "?" && c !== "+" && l--, u = "";
        break;
      default:
        t("Unknown state");
        break;
    }
  }
  return n === ye.ParamRegExp && t(`Unfinished custom RegExp for param "${d}"`), f(), i(), r;
}
const ao = "[^/]+?", Cu = {
  sensitive: !1,
  strict: !1,
  start: !0,
  end: !0
};
var Oe = /* @__PURE__ */ (function(e) {
  return e[e._multiplier = 10] = "_multiplier", e[e.Root = 90] = "Root", e[e.Segment = 40] = "Segment", e[e.SubSegment = 30] = "SubSegment", e[e.Static = 40] = "Static", e[e.Dynamic = 20] = "Dynamic", e[e.BonusCustomRegExp = 10] = "BonusCustomRegExp", e[e.BonusWildcard = -50] = "BonusWildcard", e[e.BonusRepeatable = -20] = "BonusRepeatable", e[e.BonusOptional = -8] = "BonusOptional", e[e.BonusStrict = 0.7000000000000001] = "BonusStrict", e[e.BonusCaseSensitive = 0.25] = "BonusCaseSensitive", e;
})(Oe || {});
const co = /[.+*?^${}()[\]/\\|]/g;
function xu(e, t) {
  const n = ae({}, Cu, t), s = [];
  let r = n.start ? "^" : "";
  const o = [], i = e.some((u) => u.some((f) => f.type === st.Param && /\\[1-9k]/.test(f.regexp || "")));
  for (const u of e) {
    const f = u.length ? [] : [Oe.Root];
    n.strict && !u.length && (r += "/");
    for (let p = 0; p < u.length; p++) {
      const m = u[p];
      let w = Oe.Segment + (n.sensitive ? Oe.BonusCaseSensitive : 0);
      if (m.type === st.Static)
        p || (r += "/"), r += m.value.replace(co, "\\$&"), w += Oe.Static;
      else if (m.type === st.Param) {
        const { value: y, repeatable: E, optional: $, regexp: O } = m;
        o.push({
          name: y,
          repeatable: E,
          optional: $
        });
        const V = O || ao;
        if (V !== ao) {
          w += Oe.BonusCustomRegExp;
          try {
            `${V}`;
          } catch (N) {
            throw new Error(`Invalid custom RegExp for param "${y}" (${V}): ` + N.message);
          }
        }
        let M = E ? `((?:${V})(?:/(?:${V}))*)` : `(${V})`;
        const j = u[p + 1], B = u[p + 2];
        !i && !O && !E && B && B.type === st.Param && !B.regexp && j.type === st.Static && (M = `([^/](?:(?!${j.value.replace(co, "\\$&")})[^/])*)`), p || (M = $ && u.length < 2 ? `(?:/${M})` : "/" + M), $ && (M += "?"), r += M, w += Oe.Dynamic, $ && (w += Oe.BonusOptional), E && (w += Oe.BonusRepeatable), V === ".*" && (w += Oe.BonusWildcard);
      }
      f.push(w);
    }
    s.push(f);
  }
  if (n.strict && n.end) {
    const u = s.length - 1;
    s[u][s[u].length - 1] += Oe.BonusStrict;
  }
  n.strict || (r += "/?"), n.end ? r += "$" : n.strict && !r.endsWith("/") && (r += "(?:/|$)");
  const l = new RegExp(r, n.sensitive ? "" : "i");
  function c(u) {
    const f = u.match(l), p = {};
    if (!f) return null;
    for (let m = 1; m < f.length; m++) {
      const w = f[m] || "", y = o[m - 1];
      p[y.name] = w && y.repeatable ? w.split("/") : w;
    }
    return p;
  }
  function d(u) {
    let f = "", p = !1;
    for (const m of e) {
      (!p || !f.endsWith("/")) && (f += "/"), p = !1;
      for (const w of m) if (w.type === st.Static) f += w.value;
      else if (w.type === st.Param) {
        const { value: y, repeatable: E, optional: $ } = w, O = y in u ? u[y] : "";
        if (Qe(O) && !E) throw new Error(`Provided param "${y}" is an array but it is not repeatable (* or + modifiers)`);
        const V = Qe(O) ? O.join("/") : O;
        if (!V) if ($)
          m.length < 2 && (f.endsWith("/") ? f = f.slice(0, -1) : p = !0);
        else throw new Error(`Missing required param "${y}"`);
        f += V;
      }
    }
    return f || "/";
  }
  return {
    re: l,
    score: s,
    keys: o,
    parse: c,
    stringify: d
  };
}
function Eu(e, t) {
  let n = 0;
  for (; n < e.length && n < t.length; ) {
    const s = t[n] - e[n];
    if (s) return s;
    n++;
  }
  return e.length < t.length ? e.length === 1 && e[0] === Oe.Static + Oe.Segment ? -1 : 1 : e.length > t.length ? t.length === 1 && t[0] === Oe.Static + Oe.Segment ? 1 : -1 : 0;
}
function el(e, t) {
  let n = 0;
  const s = e.score, r = t.score;
  for (; n < s.length && n < r.length; ) {
    const o = Eu(s[n], r[n]);
    if (o) return o;
    n++;
  }
  if (Math.abs(r.length - s.length) === 1) {
    if (uo(s)) return 1;
    if (uo(r)) return -1;
  }
  return r.length - s.length;
}
function uo(e) {
  const t = e[e.length - 1];
  return e.length > 0 && t[t.length - 1] < 0;
}
const Su = {
  strict: !1,
  end: !0,
  sensitive: !1
};
function Au(e, t, n) {
  const s = xu(ku(e.path), n), r = ae(s, {
    record: e,
    parent: t,
    children: [],
    alias: []
  });
  return t && !r.record.aliasOf == !t.record.aliasOf && t.children.push(r), r;
}
function Ru(e, t) {
  const n = [], s = /* @__PURE__ */ new Map();
  t = to(Su, t);
  function r(f) {
    return s.get(f);
  }
  function o(f, p, m) {
    const w = !m, y = ho(f);
    y.aliasOf = m && m.record;
    const E = to(t, f), $ = [y];
    if ("alias" in f) {
      const M = typeof f.alias == "string" ? [f.alias] : f.alias;
      for (const j of M) $.push(ho(ae({}, y, {
        components: m ? m.record.components : y.components,
        path: j,
        aliasOf: m ? m.record : y
      })));
    }
    let O, V;
    for (const M of $) {
      const { path: j } = M;
      if (p && j[0] !== "/") {
        const B = p.record.path, N = B[B.length - 1] === "/" ? "" : "/";
        M.path = p.record.path + (j && N + j);
      }
      if (O = Au(M, p, E), m ? m.alias.push(O) : (V = V || O, V !== O && V.alias.push(O), w && f.name && !po(O) && i(f.name)), tl(O) && c(O), y.children) {
        const B = y.children;
        for (let N = 0; N < B.length; N++) o(B[N], O, m && m.children[N]);
      }
      m = m || O;
    }
    return V ? () => {
      i(V);
    } : bn;
  }
  function i(f) {
    if (Yi(f)) {
      const p = s.get(f);
      p && (s.delete(f), n.splice(n.indexOf(p), 1), p.children.forEach(i), p.alias.forEach(i));
    } else {
      const p = n.indexOf(f);
      p > -1 && (n.splice(p, 1), f.record.name && s.delete(f.record.name), f.children.forEach(i), f.alias.forEach(i));
    }
  }
  function l() {
    return n;
  }
  function c(f) {
    const p = Tu(f, n);
    n.splice(p, 0, f), f.record.name && !po(f) && s.set(f.record.name, f);
  }
  function d(f, p) {
    let m, w = {}, y, E;
    if ("name" in f && f.name) {
      if (m = s.get(f.name), !m) throw en(me.MATCHER_NOT_FOUND, { location: f });
      E = m.record.name, w = ae(fo(p.params, m.keys.filter((V) => !V.optional).concat(m.parent ? m.parent.keys.filter((V) => V.optional) : []).map((V) => V.name)), f.params && fo(f.params, m.keys.map((V) => V.name))), y = m.stringify(w);
    } else if (f.path != null)
      y = f.path, m = n.find((V) => V.re.test(y)), m && (w = m.parse(y), E = m.record.name);
    else {
      if (m = p.name ? s.get(p.name) : n.find((V) => V.re.test(p.path)), !m) throw en(me.MATCHER_NOT_FOUND, {
        location: f,
        currentLocation: p
      });
      E = m.record.name, w = ae({}, p.params, f.params), y = m.stringify(w);
    }
    const $ = [];
    let O = m;
    for (; O; )
      $.unshift(O.record), O = O.parent;
    return {
      name: E,
      path: y,
      params: w,
      matched: $,
      meta: Pu($)
    };
  }
  e.forEach((f) => o(f));
  function u() {
    n.length = 0, s.clear();
  }
  return {
    addRoute: o,
    resolve: d,
    removeRoute: i,
    clearRoutes: u,
    getRoutes: l,
    getRecordMatcher: r
  };
}
function fo(e, t) {
  const n = {};
  for (const s of t) s in e && (n[s] = e[s]);
  return n;
}
function ho(e) {
  const t = {
    path: e.path,
    redirect: e.redirect,
    name: e.name,
    meta: e.meta || {},
    aliasOf: e.aliasOf,
    beforeEnter: e.beforeEnter,
    props: $u(e),
    children: e.children || [],
    instances: {},
    leaveGuards: /* @__PURE__ */ new Set(),
    updateGuards: /* @__PURE__ */ new Set(),
    enterCallbacks: {},
    components: "components" in e ? e.components || null : e.component && { default: e.component }
  };
  return Object.defineProperty(t, "mods", { value: {} }), t;
}
function $u(e) {
  const t = {}, n = e.props || !1;
  if ("component" in e) t.default = n;
  else for (const s in e.components) t[s] = typeof n == "object" ? n[s] : n;
  return t;
}
function po(e) {
  for (; e; ) {
    if (e.record.aliasOf) return !0;
    e = e.parent;
  }
  return !1;
}
function Pu(e) {
  return e.reduce((t, n) => ae(t, n.meta), {});
}
function Tu(e, t) {
  let n = 0, s = t.length;
  for (; n !== s; ) {
    const o = n + s >> 1;
    el(e, t[o]) < 0 ? s = o : n = o + 1;
  }
  const r = Ou(e);
  return r && (s = t.lastIndexOf(r, s - 1)), s;
}
function Ou(e) {
  let t = e;
  for (; t = t.parent; ) if (tl(t) && el(e, t) === 0) return t;
}
function tl({ record: e }) {
  return !!(e.name || e.components && Object.keys(e.components).length || e.redirect);
}
function go(e) {
  const t = it(dr), n = it(Xi), s = Ce(() => {
    const c = Y(e.to);
    return t.resolve(c);
  }), r = Ce(() => {
    const { matched: c } = s.value, { length: d } = c, u = c[d - 1], f = n.matched;
    if (!u || !f.length) return -1;
    const p = f.findIndex(Zt.bind(null, u));
    if (p > -1) return p;
    const m = mo(c[d - 2]);
    return d > 1 && mo(u) === m && f[f.length - 1].path !== m ? f.findIndex(Zt.bind(null, c[d - 2])) : p;
  }), o = Ce(() => r.value > -1 && ju(n.params, s.value.params)), i = Ce(() => r.value > -1 && r.value === n.matched.length - 1 && Ji(n.params, s.value.params));
  function l(c = {}) {
    if (Du(c)) {
      const d = t[Y(e.replace) ? "replace" : "push"](Y(e.to)).catch(bn);
      return e.viewTransition && typeof document < "u" && "startViewTransition" in document && document.startViewTransition(() => d), d;
    }
    return Promise.resolve();
  }
  return {
    route: s,
    href: Ce(() => s.value.href),
    isActive: o,
    isExactActive: i,
    navigate: l
  };
}
function Iu(e) {
  return e.length === 1 ? e[0] : e;
}
const Nu = /* @__PURE__ */ li({
  name: "RouterLink",
  compatConfig: { MODE: 3 },
  props: {
    to: {
      type: [String, Object],
      required: !0
    },
    replace: Boolean,
    activeClass: String,
    exactActiveClass: String,
    custom: Boolean,
    ariaCurrentValue: {
      type: String,
      default: "page"
    },
    viewTransition: Boolean
  },
  useLink: go,
  setup(e, { slots: t }) {
    const n = /* @__PURE__ */ nn(go(e)), { options: s } = it(dr), r = Ce(() => ({
      [vo(e.activeClass, s.linkActiveClass, "router-link-active")]: n.isActive,
      [vo(e.exactActiveClass, s.linkExactActiveClass, "router-link-exact-active")]: n.isExactActive
    }));
    return () => {
      const o = t.default && Iu(t.default(n));
      return e.custom ? o : Ni("a", {
        "aria-current": n.isExactActive ? e.ariaCurrentValue : null,
        href: n.href,
        onClick: n.navigate,
        class: r.value
      }, o);
    };
  }
}), Mu = Nu;
function Du(e) {
  if (!(e.metaKey || e.altKey || e.ctrlKey || e.shiftKey) && !e.defaultPrevented && !(e.button !== void 0 && e.button !== 0)) {
    if (e.currentTarget && e.currentTarget.getAttribute) {
      const t = e.currentTarget.getAttribute("target");
      if (/\b_blank\b/i.test(t)) return;
    }
    return e.preventDefault && e.preventDefault(), !0;
  }
}
function ju(e, t) {
  for (const n in t) {
    const s = t[n], r = e[n];
    if (typeof s == "string") {
      if (s !== r) return !1;
    } else if (!Qe(r) || r.length !== s.length || s.some((o, i) => o.valueOf() !== r[i].valueOf())) return !1;
  }
  return !0;
}
function mo(e) {
  return e ? e.aliasOf ? e.aliasOf.path : e.path : "";
}
const vo = (e, t, n) => e ?? t ?? n, Fu = /* @__PURE__ */ li({
  name: "RouterView",
  inheritAttrs: !1,
  props: {
    name: {
      type: String,
      default: "default"
    },
    route: Object
  },
  compatConfig: { MODE: 3 },
  setup(e, { attrs: t, slots: n }) {
    const s = it(Ws), r = Ce(() => e.route || s.value), o = it(io, 0), i = Ce(() => {
      let d = Y(o);
      const { matched: u } = r.value;
      let f;
      for (; (f = u[d]) && !f.components; ) d++;
      return d;
    }), l = Ce(() => r.value.matched[i.value]);
    Dn(io, Ce(() => i.value + 1)), Dn(hu, l), Dn(Ws, r);
    const c = /* @__PURE__ */ oe();
    return Rt(() => [
      c.value,
      l.value,
      e.name
    ], ([d, u, f], [p, m, w]) => {
      u && (u.instances[f] = d, m && m !== u && d && d === p && (u.leaveGuards.size || (u.leaveGuards = m.leaveGuards), u.updateGuards.size || (u.updateGuards = m.updateGuards))), d && u && (!m || !Zt(u, m) || !p) && (u.enterCallbacks[f] || []).forEach((y) => y(d));
    }, { flush: "post" }), () => {
      const d = r.value, u = e.name, f = l.value, p = f && f.components[u];
      if (!p) return bo(n.default, {
        Component: p,
        route: d
      });
      const m = f.props[u], w = m ? m === !0 ? d.params : typeof m == "function" ? m(d) : m : null, E = Ni(p, ae({}, w, t, {
        onVnodeUnmounted: ($) => {
          $.component.isUnmounted && (f.instances[u] = null);
        },
        ref: c
      }));
      return bo(n.default, {
        Component: E,
        route: d
      }) || E;
    };
  }
});
function bo(e, t) {
  if (!e) return null;
  const n = e(t);
  return n.length === 1 ? n[0] : n;
}
const Lu = Fu;
function Bu(e) {
  const t = Ru(e.routes, e), n = e.parseQuery || fu, s = e.stringifyQuery || oo, r = e.history, o = an(), i = an(), l = an(), c = /* @__PURE__ */ qo(wt);
  let d = wt;
  Gt && e.scrollBehavior && "scrollRestoration" in history && (history.scrollRestoration = "manual");
  const u = Ss.bind(null, (x) => "" + x), f = Ss.bind(null, zc), p = Ss.bind(null, Sn);
  function m(x, H) {
    let D, W;
    return Yi(x) ? (D = t.getRecordMatcher(x), W = H) : W = x, t.addRoute(W, D);
  }
  function w(x) {
    const H = t.getRecordMatcher(x);
    H && t.removeRoute(H);
  }
  function y() {
    return t.getRoutes().map((x) => x.record);
  }
  function E(x) {
    return !!t.getRecordMatcher(x);
  }
  function $(x, H) {
    if (H = ae({}, H || c.value), typeof x == "string") {
      const v = As(n, x, H.path), k = t.resolve({ path: v.path }, H), S = r.createHref(v.fullPath);
      return ae(v, k, {
        params: p(k.params),
        hash: Sn(v.hash),
        redirectedFrom: void 0,
        href: S
      });
    }
    let D;
    if (x.path != null)
      D = ae({}, x, { path: As(n, x.path, H.path).path });
    else {
      const v = ae({}, x.params);
      for (const k in v) v[k] == null && delete v[k];
      D = ae({}, x, { params: f(v) }), H.params = f(H.params);
    }
    const W = t.resolve(D, H), se = x.hash || "";
    W.params = u(p(W.params));
    const h = Qc(s, ae({}, x, {
      hash: Gc(se),
      path: W.path
    })), g = r.createHref(h);
    return ae({
      fullPath: h,
      hash: se,
      query: s === oo ? du(x.query) : x.query || {}
    }, W, {
      redirectedFrom: void 0,
      href: g
    });
  }
  function O(x) {
    return typeof x == "string" ? As(n, x, c.value.path) : ae({}, x);
  }
  function V(x, H) {
    if (d !== x) return en(me.NAVIGATION_CANCELLED, {
      from: H,
      to: x
    });
  }
  function M(x) {
    return N(x);
  }
  function j(x) {
    return M(ae(O(x), { replace: !0 }));
  }
  function B(x, H) {
    const D = x.matched[x.matched.length - 1];
    if (D && D.redirect) {
      const { redirect: W } = D;
      let se = typeof W == "function" ? W(x, H) : W;
      return typeof se == "string" && (se = se.includes("?") || se.includes("#") ? se = O(se) : { path: se }, se.params = {}), ae({
        query: x.query,
        hash: x.hash,
        params: se.path != null ? {} : x.params
      }, se);
    }
  }
  function N(x, H) {
    const D = d = $(x), W = c.value, se = x.state, h = x.force, g = x.replace === !0, v = B(D, W);
    if (v) return N(ae(O(v), {
      state: typeof v == "object" ? ae({}, se, v.state) : se,
      force: h,
      replace: g
    }), H || D);
    const k = D;
    k.redirectedFrom = H;
    let S;
    return !h && Xc(s, W, D) && (S = en(me.NAVIGATION_DUPLICATED, {
      to: k,
      from: W
    }), Ve(W, W, !0, !1)), (S ? Promise.resolve(S) : ne(k, W)).catch((C) => ut(C) ? ut(C, me.NAVIGATION_GUARD_REDIRECT) ? C : $e(C) : ee(C, k, W)).then((C) => {
      if (C) {
        if (ut(C, me.NAVIGATION_GUARD_REDIRECT))
          return N(ae({ replace: g }, O(C.to), {
            state: typeof C.to == "object" ? ae({}, se, C.to.state) : se,
            force: h
          }), H || k);
      } else C = we(k, W, !0, g, se);
      return ge(k, W, C), C;
    });
  }
  function F(x, H) {
    const D = V(x, H);
    return D ? Promise.reject(D) : Promise.resolve();
  }
  function U(x) {
    const H = Vt.values().next().value;
    return H && typeof H.runWithContext == "function" ? H.runWithContext(x) : x();
  }
  function ne(x, H) {
    let D;
    const [W, se, h] = pu(x, H);
    D = $s(W.reverse(), "beforeRouteLeave", x, H);
    for (const v of W) v.leaveGuards.forEach((k) => {
      D.push(St(k, x, H));
    });
    const g = F.bind(null, x, H);
    return D.push(g), He(D).then(() => {
      D = [];
      for (const v of o.list()) D.push(St(v, x, H));
      return D.push(g), He(D);
    }).then(() => {
      D = $s(se, "beforeRouteUpdate", x, H);
      for (const v of se) v.updateGuards.forEach((k) => {
        D.push(St(k, x, H));
      });
      return D.push(g), He(D);
    }).then(() => {
      D = [];
      for (const v of h) if (v.beforeEnter) if (Qe(v.beforeEnter)) for (const k of v.beforeEnter) D.push(St(k, x, H));
      else D.push(St(v.beforeEnter, x, H));
      return D.push(g), He(D);
    }).then(() => (x.matched.forEach((v) => v.enterCallbacks = {}), D = $s(h, "beforeRouteEnter", x, H, U), D.push(g), He(D))).then(() => {
      D = [];
      for (const v of i.list()) D.push(St(v, x, H));
      return D.push(g), He(D);
    }).catch((v) => ut(v, me.NAVIGATION_CANCELLED) ? v : Promise.reject(v));
  }
  function ge(x, H, D) {
    l.list().forEach((W) => U(() => W(x, H, D)));
  }
  function we(x, H, D, W, se) {
    const h = V(x, H);
    if (h) return h;
    const g = H === wt, v = Gt ? history.state : {};
    D && (W || g ? r.replace(x.fullPath, ae({ scroll: g && v && v.scroll }, se)) : r.push(x.fullPath, se)), c.value = x, Ve(x, H, D, g), $e();
  }
  let ke;
  function at() {
    ke || (ke = r.listen((x, H, D) => {
      if (!Ot.listening) return;
      const W = $(x), se = B(W, Ot.currentRoute.value);
      if (se) {
        N(ae(se, {
          replace: !0,
          force: !0
        }), W).catch(bn);
        return;
      }
      d = W;
      const h = c.value;
      Gt && iu(ro(h.fullPath, D.delta), ps()), ne(W, h).catch((g) => ut(g, me.NAVIGATION_ABORTED | me.NAVIGATION_CANCELLED) ? g : ut(g, me.NAVIGATION_GUARD_REDIRECT) ? (N(ae(O(g.to), { force: !0 }), W).then((v) => {
        ut(v, me.NAVIGATION_ABORTED | me.NAVIGATION_DUPLICATED) && !D.delta && D.type === Ks.pop && r.go(-1, !1);
      }).catch(bn), Promise.reject()) : (D.delta && r.go(-D.delta, !1), ee(g, W, h))).then((g) => {
        g = g || we(W, h, !1), g && (D.delta && !ut(g, me.NAVIGATION_CANCELLED) ? r.go(-D.delta, !1) : D.type === Ks.pop && ut(g, me.NAVIGATION_ABORTED | me.NAVIGATION_DUPLICATED) && r.go(-1, !1)), ge(W, h, g);
      }).catch(bn);
    }));
  }
  let Ge = an(), Z = an(), G;
  function ee(x, H, D) {
    $e(x);
    const W = Z.list();
    return W.length ? W.forEach((se) => se(x, H, D)) : console.error(x), Promise.reject(x);
  }
  function Ne() {
    return G && c.value !== wt ? Promise.resolve() : new Promise((x, H) => {
      Ge.add([x, H]);
    });
  }
  function $e(x) {
    return G || (G = !x, at(), Ge.list().forEach(([H, D]) => x ? D(x) : H()), Ge.reset()), x;
  }
  function Ve(x, H, D, W) {
    const { scrollBehavior: se } = e;
    if (!Gt || !se) return Promise.resolve();
    const h = !D && lu(ro(x.fullPath, 0)) || (W || !D) && history.state && history.state.scroll || null;
    return $t().then(() => se(x, H, h)).then((g) => g && ou(g)).catch((g) => ee(g, x, H));
  }
  const Me = (x) => r.go(x);
  let Bt;
  const Vt = /* @__PURE__ */ new Set(), Ot = {
    currentRoute: c,
    listening: !0,
    addRoute: m,
    removeRoute: w,
    clearRoutes: t.clearRoutes,
    hasRoute: E,
    getRoutes: y,
    resolve: $,
    options: e,
    push: M,
    replace: j,
    go: Me,
    back: () => Me(-1),
    forward: () => Me(1),
    beforeEach: o.add,
    beforeResolve: i.add,
    afterEach: l.add,
    onError: Z.add,
    isReady: Ne,
    install(x) {
      x.component("RouterLink", Mu), x.component("RouterView", Lu), x.config.globalProperties.$router = Ot, Object.defineProperty(x.config.globalProperties, "$route", {
        enumerable: !0,
        get: () => Y(c)
      }), Gt && !Bt && c.value === wt && (Bt = !0, M(r.location).catch((W) => {
      }));
      const H = {};
      for (const W in wt) Object.defineProperty(H, W, {
        get: () => c.value[W],
        enumerable: !0
      });
      x.provide(dr, Ot), x.provide(Xi, /* @__PURE__ */ Wo(H)), x.provide(Ws, c);
      const D = x.unmount;
      Vt.add(x), x.unmount = function() {
        Vt.delete(x), Vt.size < 1 && (d = wt, ke && ke(), ke = null, c.value = wt, Bt = !1, G = !1), D();
      };
    }
  };
  function He(x) {
    return x.reduce((H, D) => H.then(() => U(D)), Promise.resolve());
  }
  return Ot;
}
const Vu = {
  class: "calendar-filters",
  role: "group",
  "aria-label": "节点筛选"
}, Hu = ["aria-pressed", "onClick"], Cp = {
  __name: "CalendarFilters",
  props: { options: Array, selected: String },
  emits: ["select"],
  setup(e) {
    return (t, n) => (b(), _("div", Vu, [
      (b(!0), _(K, null, ie(e.options, ([s, r]) => (b(), _("button", {
        key: s,
        type: "button",
        "aria-pressed": e.selected === s,
        onClick: (o) => t.$emit("select", s)
      }, A(r), 9, Hu))), 128))
    ]));
  }
}, Uu = [
  ["class-1", "1类新药"],
  ["class-2", "2类新药"],
  ["fda-cder", "FDA CDER"],
  ["compound", "复方药物"]
], gs = /* @__PURE__ */ Hi("navigation", {
  state: () => ({
    page: "daily",
    active: "",
    label: "",
    board: "",
    menu: "",
    account: "",
    status: "",
    exitLabel: "",
    canAsk: !1
  })
}), Ku = ["aria-current"], Gu = ["aria-current"], Wu = ["aria-current"], qu = ["aria-current"], _o = {
  __name: "PrimaryLinks",
  setup(e) {
    const t = gs();
    return (n, s) => (b(), _(K, null, [
      a("a", {
        class: "workbench-nav-link",
        "data-view": "pulse",
        "aria-current": Y(t).active === "pulse" ? "page" : null,
        href: "#/app/pulse",
        "aria-label": "资讯"
      }, [...s[0] || (s[0] = [
        a("svg", {
          class: "ic",
          "aria-hidden": "true",
          viewBox: "0 0 16 16",
          fill: "none",
          stroke: "currentColor",
          "stroke-width": "1.5",
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        }, [
          a("path", { d: "M1.5 8h2.6l1.8-4.4 3.2 8.8 1.8-4.4h3.6" })
        ], -1),
        a("span", { class: "lbl" }, "资讯", -1)
      ])], 8, Ku),
      a("a", {
        class: "workbench-nav-link",
        href: "#/app/daily",
        "aria-label": "洞察报告",
        "data-view": "daily",
        "aria-current": Y(t).active === "daily" ? "page" : null
      }, [...s[1] || (s[1] = [
        a("svg", {
          class: "ic",
          "aria-hidden": "true",
          viewBox: "0 0 16 16",
          fill: "none",
          stroke: "currentColor",
          "stroke-width": "1.5",
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        }, [
          a("path", { d: "M3.5 2.2h9v11.6h-9z" }),
          a("path", { d: "M5.6 5.2h4.8M5.6 7.6h4.8M5.6 10h3.2" })
        ], -1),
        a("span", { class: "lbl" }, "洞察报告", -1)
      ])], 8, Gu),
      a("a", {
        class: "workbench-nav-link",
        "data-view": "calendar",
        "aria-current": Y(t).active === "calendar" ? "page" : null,
        href: "#/app/calendar",
        "aria-label": "关键日历"
      }, [...s[2] || (s[2] = [
        a("svg", {
          class: "ic",
          "aria-hidden": "true",
          viewBox: "0 0 16 16",
          fill: "none",
          stroke: "currentColor",
          "stroke-width": "1.5",
          "stroke-linecap": "round"
        }, [
          a("rect", {
            x: "2",
            y: "3",
            width: "12",
            height: "11",
            rx: "1.5"
          }),
          a("path", { d: "M2 6.8h12M5.2 1.8v2.4M10.8 1.8v2.4" })
        ], -1),
        a("span", { class: "lbl" }, "关键日历", -1)
      ])], 8, Wu),
      a("a", {
        class: "workbench-nav-link",
        "data-view": "topics",
        "aria-current": Y(t).active === "topics" ? "page" : null,
        href: "#/app/topics",
        "aria-label": "专题"
      }, [...s[3] || (s[3] = [
        a("svg", {
          class: "ic",
          "aria-hidden": "true",
          viewBox: "0 0 16 16",
          fill: "none",
          stroke: "currentColor",
          "stroke-width": "1.5",
          "stroke-linejoin": "round"
        }, [
          a("path", { d: "M8 1.8l6 3-6 3-6-3z" }),
          a("path", { d: "M2 8.2l6 3 6-3M2 11.6l6 3 6-3" })
        ], -1),
        a("span", { class: "lbl" }, "专题", -1)
      ])], 8, qu)
    ], 64));
  }
}, zu = ["aria-expanded", "aria-controls", "aria-current", "onKeydown"], Ju = {
  key: 0,
  class: "ic",
  "aria-hidden": "true",
  viewBox: "0 0 16 16",
  fill: "none",
  stroke: "currentColor",
  "stroke-width": "1.5",
  "stroke-linecap": "round",
  "stroke-linejoin": "round"
}, Yu = ["id", "hidden"], Qu = { class: "workbench-radar-links" }, Xu = ["data-radar-board", "href", "aria-current"], yo = {
  __name: "RadarMenu",
  props: { desktop: Boolean },
  setup(e) {
    const t = e, n = gs(), s = t.desktop ? "radar-nav-desktop" : "radar-nav-mobile", r = Ce(() => n.menu === s), o = /* @__PURE__ */ oe(null), i = /* @__PURE__ */ oe(null);
    function l() {
      r.value && (n.menu = "");
    }
    function c(f) {
      t.desktop && f.pointerType === "mouse" && !i.value.contains(document.activeElement) && l();
    }
    async function d() {
      n.menu = s, await $t(), i.value.querySelector("a")?.focus();
    }
    function u(f) {
      r.value && (f.preventDefault(), f.stopPropagation(), l(), o.value.focus({ preventScroll: !0 }));
    }
    return (f, p) => (b(), _("div", {
      class: "workbench-radar-nav",
      onPointerenter: p[1] || (p[1] = (m) => e.desktop && m.pointerType === "mouse" && (Y(n).menu = Y(s))),
      onPointerleave: c,
      onKeydown: Qr(u, ["esc"]),
      onFocusout: p[2] || (p[2] = (m) => !m.currentTarget.contains(m.relatedTarget) && l())
    }, [
      a("button", {
        class: "workbench-nav-link",
        "data-view": "radar",
        type: "button",
        "aria-expanded": r.value,
        "aria-controls": Y(s),
        ref_key: "trigger",
        ref: o,
        "aria-current": Y(n).active === "radar" ? "page" : null,
        onClick: p[0] || (p[0] = (m) => Y(n).menu = e.desktop && m.pointerType === "mouse" || !r.value ? Y(s) : ""),
        onKeydown: Qr(ur(d, ["prevent"]), ["down"])
      }, [
        e.desktop ? te("", !0) : (b(), _("svg", Ju, [...p[3] || (p[3] = [
          a("path", { d: "M2 12.6l3.8-4.4 2.8 2.6 4.6-6" }, null, -1),
          a("path", { d: "M10.6 4.8h2.6v2.6" }, null, -1)
        ])])),
        p[4] || (p[4] = qe("态势总览", -1)),
        p[5] || (p[5] = a("svg", {
          class: "workbench-radar-chevron",
          "aria-hidden": "true",
          viewBox: "0 0 16 16",
          fill: "none",
          stroke: "currentColor",
          "stroke-width": "1.5",
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        }, [
          a("path", { d: "m4 6 4 4 4-4" })
        ], -1))
      ], 40, zu),
      a("div", {
        class: "workbench-radar-menu",
        id: Y(s),
        hidden: !r.value,
        ref_key: "panel",
        ref: i
      }, [
        a("div", Qu, [
          (b(!0), _(K, null, ie(Y(Uu), ([m, w]) => (b(), _("a", {
            key: m,
            "data-radar-board": m,
            href: "#/app/radar/" + m,
            "aria-current": Y(n).board === m ? "page" : null,
            onClick: l
          }, A(w), 9, Xu))), 128))
        ])
      ], 8, Yu)
    ], 32));
  }
}, Zu = {
  class: "ctx workbench-nav",
  id: "workbench-nav"
}, ef = ["hidden"], tf = {
  class: "workbench-primary",
  "aria-label": "主导航"
}, nf = {
  class: "workbench-module",
  id: "current-module"
}, sf = { class: "workbench-actions" }, rf = ["aria-current"], of = ["title"], lf = {
  class: "workbench-avatar",
  "aria-hidden": "true"
}, af = {
  class: "workbench-menu",
  id: "account-menu",
  popover: "auto"
}, cf = { class: "workbench-account" }, uf = { id: "account-name" }, ff = { id: "account-status" }, df = ["aria-current"], hf = {
  class: "workbench-menu",
  id: "workbench-menu",
  popover: "auto",
  "aria-label": "窄屏主导航"
}, pf = ["aria-current"], gf = ["aria-current"], mf = {
  __name: "WorkbenchNav",
  props: { demo: Boolean },
  setup(e) {
    const t = gs();
    return (n, s) => (b(), _(K, null, [
      s[16] || (s[16] = a("button", {
        class: "workbench-reveal",
        id: "workbench-reveal",
        type: "button",
        "aria-label": "展开顶部导航",
        "aria-controls": "workbench-nav",
        hidden: ""
      }, [
        a("svg", {
          "aria-hidden": "true",
          viewBox: "0 0 20 20",
          width: "16",
          height: "16",
          fill: "none",
          stroke: "currentColor",
          "stroke-width": "1.8",
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        }, [
          a("path", { d: "m4 8 6 5 6-5" })
        ])
      ], -1)),
      a("header", Zu, [
        s[14] || (s[14] = a("a", {
          class: "workbench-brand",
          href: "#/home",
          "aria-label": "BioRadar 官网首页"
        }, [
          a("svg", {
            class: "product-wordmark",
            viewBox: "-5 -6 366 82",
            "aria-hidden": "true"
          }, [
            a("use", {
              href: "#bioradar-wordmark",
              x: "-5",
              y: "-6",
              width: "356",
              height: "74"
            })
          ]),
          a("span", { class: "portal-subtitle" }, "生物医药情报系统")
        ], -1)),
        s[15] || (s[15] = a("form", {
          class: "portal-search",
          role: "search",
          "aria-label": "资讯检索"
        }, [
          a("input", {
            type: "search",
            class: "pulse-search",
            "aria-label": "搜索已加载资讯",
            placeholder: "搜索资讯标题、摘要或主体"
          }),
          a("button", { type: "submit" }, [
            a("svg", {
              class: "portal-icon",
              "aria-hidden": "true",
              viewBox: "0 0 24 24"
            }, [
              a("circle", {
                cx: "10",
                cy: "10",
                r: "7"
              }),
              a("path", { d: "m15 15 6 6" })
            ]),
            qe("搜索")
          ])
        ], -1)),
        a("nav", {
          class: "portal-links",
          hidden: !Y(t).canAsk,
          "aria-label": "常用入口"
        }, [...s[0] || (s[0] = [
          a("a", { href: "#/app/pulse/ask" }, [
            a("svg", {
              class: "portal-icon",
              "aria-hidden": "true",
              viewBox: "0 0 24 24"
            }, [
              a("path", { d: "M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H10l-5 4v-4H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1 M7 9h10M7 12.5h6" })
            ]),
            qe("问雷达")
          ], -1)
        ])], 8, ef),
        a("nav", tf, [
          _e(_o),
          _e(yo, { desktop: "" })
        ]),
        a("span", nf, A(Y(t).label), 1),
        a("div", sf, [
          a("a", {
            class: "workbench-nav-link",
            "data-view": "favorites",
            "aria-current": Y(t).active === "favorites" ? "page" : null,
            href: "#/app/favorites",
            "aria-label": "收藏"
          }, [...s[1] || (s[1] = [
            a("svg", {
              class: "ic",
              viewBox: "0 0 16 16",
              fill: "none",
              stroke: "currentColor",
              "stroke-width": "1.5",
              "stroke-linejoin": "round",
              "aria-hidden": "true"
            }, [
              a("path", { d: "M4 2.5h8v11l-4-2.8-4 2.8z" })
            ], -1),
            a("span", { class: "lbl" }, "收藏", -1)
          ])], 8, rf),
          s[3] || (s[3] = a("button", {
            class: "workbench-nav-button",
            id: "object-search",
            type: "button",
            "aria-label": "对象检索",
            title: "全局检索"
          }, [
            a("svg", {
              "aria-hidden": "true",
              viewBox: "0 0 20 20",
              fill: "none",
              stroke: "currentColor",
              "stroke-width": "1.6",
              "stroke-linecap": "round"
            }, [
              a("circle", {
                cx: "8.5",
                cy: "8.5",
                r: "5"
              }),
              a("path", { d: "m12.2 12.2 4 4" })
            ]),
            a("span", null, "对象检索")
          ], -1)),
          a("button", {
            class: "workbench-nav-button",
            id: "gateway",
            title: Y(t).account + " · " + Y(t).status,
            type: "button",
            "aria-label": "账户菜单",
            popovertarget: "account-menu"
          }, [
            a("span", lf, A(Array.from(Y(t).account)[0]), 1),
            s[2] || (s[2] = a("span", { class: "portal-account" }, [
              qe("我的账户"),
              a("svg", {
                class: "portal-icon",
                "aria-hidden": "true",
                viewBox: "0 0 24 24"
              }, [
                a("path", { d: "m6 9 6 6 6-6" })
              ])
            ], -1))
          ], 8, of),
          s[4] || (s[4] = a("button", {
            class: "workbench-nav-button",
            id: "workbench-menu-button",
            type: "button",
            "aria-label": "打开主导航",
            popovertarget: "workbench-menu"
          }, [
            a("svg", {
              "aria-hidden": "true",
              viewBox: "0 0 20 20",
              fill: "none",
              stroke: "currentColor",
              "stroke-width": "1.6",
              "stroke-linecap": "round"
            }, [
              a("path", { d: "M3 5h14M3 10h14M3 15h14" })
            ])
          ], -1))
        ]),
        a("div", af, [
          a("div", cf, [
            a("strong", uf, A(Y(t).account), 1),
            a("small", ff, A(Y(t).status), 1)
          ]),
          s[6] || (s[6] = a("button", {
            "data-account-action": "details",
            type: "button"
          }, "账号与连接", -1)),
          e.demo ? (b(), _("a", {
            key: 0,
            class: "workbench-nav-link",
            "data-view": "about",
            "aria-current": Y(t).active === "about" ? "page" : null,
            href: "#/app/about",
            "aria-label": "关于"
          }, [...s[5] || (s[5] = [
            a("svg", {
              class: "ic",
              viewBox: "0 0 16 16",
              fill: "none",
              stroke: "currentColor",
              "stroke-width": "1.5",
              "stroke-linejoin": "round",
              "aria-hidden": "true"
            }, [
              a("path", { d: "M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM8 7v4M8 4.5v1" })
            ], -1),
            a("span", { class: "lbl" }, "关于", -1)
          ])], 8, df)) : te("", !0),
          s[7] || (s[7] = Jn('<a href="#/home">官网首页</a><button data-account-action="app" type="button" class="account-app" hidden> 下载移动端 <span class="account-app__card"><img class="app-qr" alt="BioRadar APP 二维码"><span class="app-qr__label">扫码下载 BioRadar APP</span></span></button><button id="account-exit" data-account-action="exit" type="button">退出登录</button>', 3))
        ]),
        a("nav", hf, [
          _e(_o),
          _e(yo),
          a("a", {
            class: "workbench-nav-link",
            "data-view": "favorites",
            "aria-current": Y(t).active === "favorites" ? "page" : null,
            href: "#/app/favorites",
            "aria-label": "收藏"
          }, [...s[8] || (s[8] = [
            a("svg", {
              class: "ic",
              viewBox: "0 0 16 16",
              fill: "none",
              stroke: "currentColor",
              "stroke-width": "1.5",
              "stroke-linejoin": "round",
              "aria-hidden": "true"
            }, [
              a("path", { d: "M4 2.5h8v11l-4-2.8-4 2.8z" })
            ], -1),
            a("span", { class: "lbl" }, "收藏", -1)
          ])], 8, pf),
          e.demo ? (b(), _("a", {
            key: 0,
            class: "workbench-nav-link",
            "data-view": "about",
            "aria-current": Y(t).active === "about" ? "page" : null,
            href: "#/app/about",
            "aria-label": "关于"
          }, [...s[9] || (s[9] = [
            a("svg", {
              class: "ic",
              viewBox: "0 0 16 16",
              fill: "none",
              stroke: "currentColor",
              "stroke-width": "1.5",
              "stroke-linejoin": "round",
              "aria-hidden": "true"
            }, [
              a("path", { d: "M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM8 7v4M8 4.5v1" })
            ], -1),
            a("span", { class: "lbl" }, "关于", -1)
          ])], 8, gf)) : te("", !0),
          s[10] || (s[10] = a("div", { class: "workbench-menu-divider" }, null, -1)),
          s[11] || (s[11] = a("button", {
            "data-account-action": "details",
            type: "button"
          }, "账号与连接", -1)),
          s[12] || (s[12] = a("a", { href: "#/home" }, "官网首页", -1)),
          s[13] || (s[13] = a("button", {
            id: "mobile-account-exit",
            "data-account-action": "exit",
            type: "button"
          }, "退出登录", -1))
        ])
      ])
    ], 64));
  }
}, vf = ["data-page"], bf = ["hidden"], _f = ["hidden"], xp = {
  __name: "WorkbenchLayout",
  props: { demo: Boolean },
  setup(e) {
    const t = gs();
    return (n, s) => (b(), _(K, null, [
      _e(mf, { demo: e.demo }, null, 8, ["demo"]),
      a("main", {
        class: "page",
        id: "view",
        "data-page": Y(t).page
      }, [
        a("div", {
          id: "daily-view",
          hidden: Y(t).page !== "daily"
        }, [...s[0] || (s[0] = [
          a("header", { class: "report-head" }, [
            a("h1", null, "洞察报告"),
            a("div", {
              id: "report-modes",
              class: "pilltab report-modes",
              role: "group",
              "aria-label": "报告周期"
            })
          ], -1),
          Jn('<div class="report-layout"><aside class="report-tools"><div class="report-glass" id="report-wizard" hidden></div><details class="report-rail report-history" open><summary>往期报告</summary><nav id="report-history" aria-label="往期报告"></nav></details></aside><div class="report-reading" id="daily"></div></div>', 1)
        ])], 8, bf),
        a("div", {
          id: "mobile-view",
          hidden: Y(t).page === "daily"
        }, [
          Ye(n.$slots, "default")
        ], 8, _f)
      ], 8, vf)
    ], 64));
  }
}, yf = ["data-pulse-document"], wf = {
  key: 0,
  class: "pulse-card__summary"
}, kf = {
  key: 1,
  class: "pulse-card__meta"
}, Cf = {
  key: 0,
  class: "pulse-card__labels"
}, xf = {
  key: 1,
  class: "pulse-card__source"
}, Ef = { key: 0 }, Sf = ["datetime"], Ep = {
  __name: "NewsCard",
  props: { item: Object, kind: String, labels: Array, date: String, source: String, docId: [String, Number] },
  emits: ["read", "evidence"],
  setup(e) {
    return (t, n) => (b(), _(K, null, [
      (b(), Cn(ua(e.kind === "report" ? "h2" : "h3"), null, {
        default: ti(() => [
          a("button", {
            class: "feed__ttl workbench-story-link",
            type: "button",
            "data-pulse-document": e.docId,
            onClick: n[0] || (n[0] = (s) => t.$emit("read"))
          }, A(e.item.title), 9, yf)
        ]),
        _: 1
      })),
      Ye(t.$slots, "default"),
      e.item.lead || e.item.summary ? (b(), _("p", wf, A(e.item.lead || e.item.summary), 1)) : te("", !0),
      e.labels.length || e.source || e.date || e.item.version_id ? (b(), _("div", kf, [
        e.labels.length ? (b(), _("div", Cf, [
          (b(!0), _(K, null, ie(e.labels, ([s, r], o) => (b(), _("span", {
            key: o,
            class: os(["tag", r])
          }, A(s), 3))), 128))
        ])) : te("", !0),
        e.source || e.date || e.item.version_id ? (b(), _("div", xf, [
          e.source ? (b(), _("p", Ef, A(e.source), 1)) : te("", !0),
          e.date ? (b(), _("time", {
            key: 1,
            datetime: e.date
          }, A(e.date), 9, Sf)) : te("", !0),
          e.item.version_id ? (b(), _("button", {
            key: 2,
            type: "button",
            class: "pulse-card__evidence",
            onClick: n[1] || (n[1] = (s) => t.$emit("evidence"))
          }, "查看原件")) : te("", !0)
        ])) : te("", !0)
      ])) : te("", !0)
    ], 64));
  }
}, Af = { class: "pulse-day__heading" }, Rf = { class: "pulse-day__entries" }, Sp = {
  __name: "NewsTimeline",
  props: { groups: Array },
  setup(e) {
    return (t, n) => (b(!0), _(K, null, ie(e.groups, ([s, r]) => (b(), _("section", {
      key: s,
      class: "pulse-day"
    }, [
      a("header", Af, [
        a("h2", null, A(s), 1),
        a("span", null, A(r.length) + " 条", 1)
      ]),
      a("div", Rf, [
        Ye(t.$slots, "default", { cards: r })
      ])
    ]))), 128));
  }
}, $f = ["id"], Pf = {
  key: 0,
  class: "prov"
}, Tf = { class: "source-actions" }, Of = ["href"], If = ["onClick"], Ap = {
  __name: "EvidenceList",
  props: { sources: Array },
  emits: ["version"],
  setup(e) {
    function t(n) {
      if (!n) return null;
      try {
        const s = new URL(n, location.href);
        return ["http:", "https:"].includes(s.protocol) ? s.href : null;
      } catch {
        return null;
      }
    }
    return (n, s) => (b(), _(K, null, [
      a("summary", null, "证据与原件（" + A(e.sources.length) + "）", 1),
      (b(!0), _(K, null, ie(e.sources, (r, o) => (b(), _("section", {
        id: "source-" + o,
        key: o,
        tabindex: "-1",
        class: "card evidence-section"
      }, [
        a("h4", null, "[" + A(o + 1) + "] " + A(r.label || r.source_name || "参考来源"), 1),
        r.support_note ? (b(), _("p", Pf, A(r.support_note), 1)) : te("", !0),
        a("div", Tf, [
          (b(!0), _(K, null, ie(r.reader_sources, (i, l) => (b(), _(K, { key: l }, [
            t(i?.url) ? (b(), _("a", {
              key: 0,
              class: "btn btn--accent",
              href: t(i.url),
              target: "_blank",
              rel: "noopener noreferrer"
            }, A(i.title || i.name || "原始来源"), 9, Of)) : te("", !0)
          ], 64))), 128)),
          r.version_id || r.evidence_version_id ? (b(), _("button", {
            key: 0,
            type: "button",
            class: "btn",
            onClick: (i) => n.$emit("version", r.version_id || r.evidence_version_id)
          }, "查看版本存证", 8, If)) : te("", !0)
        ])
      ], 8, $f))), 128))
    ], 64));
  }
}, Nf = { class: "article-layout" }, Mf = { class: "article-reading" }, Df = {
  key: 0,
  class: "article-related"
}, jf = { class: "article-related__body" }, Ff = {
  key: 0,
  class: "prov"
}, Lf = {
  key: 1,
  role: "status"
}, Bf = {
  key: 2,
  class: "article-related__list"
}, Vf = { class: "article-related__meta" }, Hf = ["href"], Rp = {
  __name: "ArticleReader",
  props: { related: Object },
  setup(e) {
    return (t, n) => (b(), _("div", Nf, [
      a("article", Mf, [
        Ye(t.$slots, "default")
      ]),
      e.related ? (b(), _("aside", Df, [
        n[1] || (n[1] = a("h2", null, "相关资讯", -1)),
        a("div", jf, [
          e.related.loading ? (b(), _("p", Ff, "正在查找相关资讯…")) : e.related.error ? (b(), _("p", Lf, [
            qe(A(e.related.error) + " ", 1),
            e.related.retry ? (b(), _("button", {
              key: 0,
              type: "button",
              class: "btn",
              onClick: n[0] || (n[0] = (...s) => e.related.retry && e.related.retry(...s))
            }, "重试")) : te("", !0)
          ])) : (b(), _("ul", Bf, [
            (b(!0), _(K, null, ie(e.related.items, (s) => (b(), _("li", {
              key: s.href
            }, [
              a("span", Vf, A(s.meta), 1),
              a("a", {
                href: s.href
              }, A(s.title), 9, Hf)
            ]))), 128))
          ]))
        ])
      ])) : te("", !0)
    ]));
  }
}, Uf = (e, t) => {
  const n = e.__vccOpts || e;
  for (const [s, r] of t)
    n[s] = r;
  return n;
}, Kf = {}, Gf = { class: "portal-columns" }, Wf = { class: "portal-content" };
function qf(e, t) {
  return b(), _("div", Gf, [
    a("div", Wf, [
      Ye(e.$slots, "default")
    ]),
    Ye(e.$slots, "rail")
  ]);
}
const $p = /* @__PURE__ */ Uf(Kf, [["render", qf]]), zf = { class: "askbar__combo" }, Jf = ["placeholder"], Yf = {
  key: 0,
  class: "askbar__bottom"
}, Qf = { class: "ask-switch" }, Xf = { class: "pilltab pilltab--slide" }, Zf = ["aria-pressed", "disabled", "onClick"], ed = { class: "ask-wave-label" }, td = ["disabled"], nd = { class: "asksamples" }, sd = ["disabled", "onClick"], rd = { class: "ask-wave-label" }, od = { class: "toolbar workbench-controls" }, id = ["disabled"], Pp = {
  __name: "AskComposer",
  props: ["sample", "submitQuery"],
  emits: ["clear", "history", "ready"],
  setup(e, { emit: t }) {
    const n = e, s = t, r = /* @__PURE__ */ oe("query"), o = /* @__PURE__ */ oe(""), i = /* @__PURE__ */ oe(!1), l = /* @__PURE__ */ oe(), c = /* @__PURE__ */ oe(), d = /* @__PURE__ */ oe(), u = /* @__PURE__ */ oe(), f = Ce(() => r.value === "query" ? ["江苏在 ADC 与小核酸赛道和上海、北京相比位次如何？", "查询尼莫地平片持有人（MAH）与生产企业"] : ["评估 GLP-1 靶点在代谢性肝病中的机制证据强度"]), p = typeof IntersectionObserver > "u" ? null : new IntersectionObserver((j) => j.forEach((B) => B.target.classList.toggle("is-visible", B.isIntersecting)), { threshold: 0.2 }), m = {
      mounted(j) {
        p ? p.observe(j) : j.classList.add("is-visible");
      },
      unmounted(j) {
        p?.unobserve(j);
      }
    };
    function w() {
      l.value && (l.value.style.height = "auto", l.value.style.height = l.value.scrollHeight + "px");
    }
    function y() {
      o.value = "", $t(w), s("clear");
    }
    async function E(j = o.value) {
      if (!(i.value || !j.trim())) {
        o.value = j, i.value = !0, $t(w), M();
        try {
          await n.submitQuery(j.trim(), r.value);
        } finally {
          i.value = !1;
        }
      }
    }
    s("ready", E);
    const $ = /* @__PURE__ */ new Set(), O = matchMedia("(prefers-reduced-motion: reduce)");
    function V() {
      for (const j of $) j.cancel();
      $.clear(), u.value?.replaceChildren();
    }
    Lt(() => {
      p?.disconnect(), V();
    });
    function M() {
      const j = c.value, B = d.value, N = u.value;
      if (O.matches || typeof B.animate != "function") return;
      V();
      const F = N.getBoundingClientRect(), U = B.getBoundingClientRect(), ne = U.left + U.width / 2, ge = U.top + U.height / 2, we = Math.hypot(
        Math.max(ne - F.left, F.right - ne),
        Math.max(ge - F.top, F.bottom - ge)
      ), ke = 880, at = Array.from(
        j.querySelectorAll(".ask-wave-label"),
        (Z) => [Z, Z.getBoundingClientRect()]
      ), Ge = (Z, G, ee, Ne = !1) => {
        const $e = Z.animate(G, ee);
        $.add($e);
        const Ve = () => {
          $.delete($e), Ne && Z.remove();
        };
        $e.onfinish = $e.oncancel = Ve;
      };
      for (const Z of [0, 145]) {
        const G = document.createElement("span");
        G.className = "ask-wave-ring", G.style.width = 2 * we + "px", G.style.left = ne - F.left - we + "px", G.style.top = ge - F.top - we + "px", N.append(G), Ge(G, [
          { transform: "scale(.025)", opacity: 0 },
          { opacity: Z ? 0.55 : 1, offset: 0.12 },
          { opacity: Z ? 0.3 : 0.58, offset: 0.55 },
          { transform: "scale(1)", opacity: 0 }
        ], { duration: ke, delay: Z, fill: "backwards" }, !0);
      }
      for (const [Z, G] of at) {
        const ee = G.left + G.width / 2 - ne, Ne = G.top + G.height / 2 - ge, $e = Math.hypot(ee, Ne) / we * ke;
        Ge(Z, [
          { transform: "none", filter: "none" },
          {
            transform: `translate(${Math.sign(ee) * 2}px, ${Math.sign(Ne) * 3}px) skewX(-7deg) scaleY(1.13)`,
            filter: "url(#ask-glyph-wave)",
            offset: 0.23
          },
          { transform: "translateY(-1px) skewX(4deg) scaleY(.94)", filter: "url(#ask-glyph-wave)", offset: 0.56 },
          { transform: "none", filter: "none" }
        ], { duration: 330, delay: $e, easing: "ease-out" });
      }
    }
    return (j, B) => (b(), _("section", {
      ref_key: "panel",
      ref: c,
      class: "ask-composer"
    }, [
      a("form", {
        class: "askbar",
        onSubmit: B[1] || (B[1] = ur((N) => E(), ["prevent"]))
      }, [
        a("div", zf, [
          Gn(a("textarea", {
            ref_key: "box",
            ref: l,
            "onUpdate:modelValue": B[0] || (B[0] = (N) => o.value = N),
            class: "workbench-input",
            rows: "4",
            "aria-label": "问题",
            onInput: w,
            placeholder: r.value === "query" ? "查询对象、事件和指标，查看可追溯的出处。" : "按支持证据、反面解释和缺口组织材料，供研究员研判。"
          }, null, 40, Jf), [
            [Qn, o.value]
          ]),
          e.sample ? (b(), _("div", Yf, [
            a("div", Qf, [
              a("div", Xf, [
                (b(), _(K, null, ie({ query: "常规问询", deep: "深度研判" }, (N, F) => a("button", {
                  key: F,
                  type: "button",
                  "aria-pressed": r.value === F,
                  disabled: i.value,
                  onClick: (U) => {
                    r.value = F, s("clear");
                  }
                }, [
                  a("span", ed, A(N), 1)
                ], 8, Zf)), 64))
              ])
            ])
          ])) : te("", !0)
        ]),
        a("button", {
          ref_key: "sender",
          ref: d,
          type: "submit",
          class: "ask-send",
          "aria-label": "发送问题",
          disabled: i.value
        }, [...B[3] || (B[3] = [
          a("svg", {
            viewBox: "0 0 24 24",
            fill: "none",
            stroke: "currentColor",
            "stroke-width": "2",
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
            "aria-hidden": "true"
          }, [
            a("path", { d: "M5 12h14m-6-6 6 6-6 6" })
          ], -1)
        ])], 8, td)
      ], 32),
      a("div", nd, [
        (b(!0), _(K, null, ie(f.value, (N) => Gn((b(), _("button", {
          key: N,
          class: "asksample",
          disabled: i.value,
          onClick: (F) => E(N)
        }, [
          a("span", rd, A(N), 1)
        ], 8, sd)), [
          [m]
        ])), 128))
      ]),
      a("div", od, [
        a("button", {
          class: "btn ask-tool",
          "aria-label": "清空问答",
          disabled: i.value,
          onClick: y
        }, [...B[4] || (B[4] = [
          a("svg", {
            viewBox: "0 0 24 24",
            fill: "none",
            stroke: "currentColor",
            "stroke-width": "2",
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
            "aria-hidden": "true"
          }, [
            a("path", { d: "M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m10 5v6m-4-6v6" })
          ], -1)
        ])], 8, id),
        a("button", {
          class: "btn ask-tool",
          "aria-label": "历史问答",
          onClick: B[2] || (B[2] = (N) => s("history"))
        }, [...B[5] || (B[5] = [
          a("svg", {
            viewBox: "0 0 24 24",
            fill: "none",
            stroke: "currentColor",
            "stroke-width": "2",
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
            "aria-hidden": "true"
          }, [
            a("circle", {
              cx: "12",
              cy: "12",
              r: "9"
            }),
            a("path", { d: "M12 7v5l3 2" })
          ], -1)
        ])])
      ]),
      a("div", {
        ref_key: "waves",
        ref: u,
        class: "ask-wave-layer",
        "aria-hidden": "true"
      }, null, 512)
    ], 512));
  }
}, ld = {
  key: 0,
  class: "topic-editorial"
}, ad = { class: "topic-editorial-lead" }, cd = { key: 0 }, ud = {
  key: 1,
  class: "prov"
}, fd = { class: "topic-lead-actions" }, dd = { class: "topic-editorial-list" }, hd = ["onClick"], pd = {
  key: 0,
  class: "prov"
}, gd = {
  key: 1,
  class: "topic-editorial-group"
}, md = { class: "topic-editorial-list" }, vd = ["onClick"], bd = {
  key: 0,
  class: "prov"
}, _d = { class: "topic-editorial-list" }, yd = ["onClick"], wd = { class: "prov" }, kd = {
  key: 0,
  class: "prov"
}, Cd = {
  key: 0,
  class: "topic-group-summary"
}, xd = ["onClick"], Tp = {
  __name: "TopicEditorial",
  props: ["lead", "published", "official", "groups", "hasDocument"],
  emits: ["select", "read"],
  setup(e) {
    const t = (s) => s.label || s.title || s.name, n = (s) => (s.latest_report?.published_at || s.latest_report?.disclosed_date_cst || "").slice(0, 10);
    return (s, r) => (b(), _(K, null, [
      e.lead ? (b(), _("div", ld, [
        a("section", ad, [
          r[2] || (r[2] = a("h2", null, "本期推荐专题", -1)),
          r[3] || (r[3] = a("img", {
            class: "topic-photo",
            src: "./news-research.webp",
            alt: "生物医药研发示意图"
          }, null, -1)),
          a("button", {
            class: "topic-card-title workbench-story-link",
            onClick: r[0] || (r[0] = (o) => s.$emit("select", e.lead.topic_id))
          }, A(t(e.lead)), 1),
          a("p", null, A(e.lead.latest_report.title), 1),
          e.lead.latest_report.lead || e.lead.latest_report.summary ? (b(), _("p", cd, A(e.lead.latest_report.lead || e.lead.latest_report.summary), 1)) : te("", !0),
          n(e.lead) ? (b(), _("p", ud, A(n(e.lead)), 1)) : te("", !0),
          a("div", fd, [
            a("button", {
              class: "btn",
              onClick: r[1] || (r[1] = (o) => s.$emit("read", e.lead.latest_report))
            }, "查看简报与证据")
          ])
        ]),
        a("section", null, [
          r[4] || (r[4] = a("h2", null, "最近更新", -1)),
          a("ul", dd, [
            (b(!0), _(K, null, ie(e.published.slice(0, 5), (o) => (b(), _("li", {
              key: o.topic_id
            }, [
              a("button", {
                class: "workbench-story-link",
                onClick: (i) => s.$emit("select", o.topic_id)
              }, A(o.latest_report.title), 9, hd),
              n(o) ? (b(), _("p", pd, A(n(o)), 1)) : te("", !0)
            ]))), 128))
          ])
        ])
      ])) : te("", !0),
      e.official.length ? (b(), _("section", gd, [
        r[5] || (r[5] = a("h2", null, "官方专题", -1)),
        a("ul", md, [
          (b(!0), _(K, null, ie(e.official, (o) => (b(), _("li", {
            key: o.topic_id
          }, [
            a("button", {
              class: "workbench-story-link",
              onClick: (i) => s.$emit("select", o.topic_id)
            }, A(t(o)), 9, vd),
            n(o) ? (b(), _("p", bd, A(n(o)), 1)) : te("", !0)
          ]))), 128))
        ])
      ])) : te("", !0),
      (b(!0), _(K, null, ie(e.groups, ([o, i]) => (b(), _("section", {
        key: o,
        class: "topic-editorial-group"
      }, [
        a("h2", null, A(o), 1),
        a("ul", _d, [
          (b(!0), _(K, null, ie(i, (l, c) => (b(), _("li", {
            key: l.topic_id
          }, [
            a("button", {
              class: "topic-card-title workbench-story-link",
              onClick: (d) => s.$emit("select", l.topic_id)
            }, A(t(l)), 9, yd),
            a("p", wd, A(l.latest_report?.title || "暂无简报"), 1),
            n(l) ? (b(), _("p", kd, A(n(l)), 1)) : te("", !0),
            c === 0 && l.latest_report ? (b(), _(K, { key: 1 }, [
              l.latest_report.lead || l.latest_report.summary ? (b(), _("p", Cd, A(l.latest_report.lead || l.latest_report.summary), 1)) : te("", !0),
              e.hasDocument(l.latest_report) ? (b(), _("button", {
                key: 1,
                class: "workbench-story-link",
                onClick: (d) => s.$emit("read", l.latest_report)
              }, "查看简报与证据", 8, xd)) : te("", !0)
            ], 64)) : te("", !0),
            Ye(s.$slots, "follow", { entry: l })
          ]))), 128))
        ])
      ]))), 128))
    ], 64));
  }
}, Ed = { class: "prov" }, Sd = {
  key: 0,
  class: "favorite-empty"
}, Ad = {
  key: 1,
  class: "favorite-list"
}, Rd = { class: "favorite-story__body" }, $d = ["onClick"], Pd = { class: "prov" }, Td = { class: "toolbar workbench-controls" }, Od = ["onClick"], Id = ["onClick"], Op = {
  __name: "FavoritesPage",
  props: ["daily", "entries"],
  emits: ["remove"],
  setup(e) {
    return (t, n) => (b(), _(K, null, [
      a("p", Ed, "共 " + A(e.daily.length + e.entries.length) + " 条 · 收藏保存在当前浏览器", 1),
      !e.daily.length && !e.entries.length ? (b(), _("div", Sd, [
        Ye(t.$slots, "empty"),
        n[0] || (n[0] = a("a", {
          class: "btn",
          href: "#/app/pulse"
        }, "浏览资讯", -1))
      ])) : (b(), _("div", Ad, [
        (b(!0), _(K, null, ie(e.daily, (s) => (b(), _("article", {
          key: s.id || s.date + s.title,
          class: "saved-card favorite-story"
        }, [
          n[1] || (n[1] = a("img", {
            class: "favorite-photo",
            src: "./news-research.webp",
            alt: "生物医药研发示意图"
          }, null, -1)),
          a("div", Rd, [
            a("h2", null, [
              a("button", {
                class: "feed__ttl workbench-story-link",
                onClick: (r) => s.open()
              }, A(s.title), 9, $d)
            ]),
            a("p", Pd, "洞察报告 · " + A(s.date), 1)
          ]),
          a("div", Td, [
            a("button", {
              class: "btn",
              onClick: (r) => s.open()
            }, "证据卷宗", 8, Od),
            a("button", {
              class: "btn",
              onClick: (r) => t.$emit("remove", s, r.currentTarget)
            }, "取消收藏", 8, Id)
          ])
        ]))), 128)),
        (b(!0), _(K, null, ie(e.entries, (s) => (b(), _("div", {
          key: s.key
        }, [
          Ye(t.$slots, "default", {
            item: s.item
          })
        ]))), 128))
      ]))
    ], 64));
  }
}, Nd = { class: "report-cover" }, Md = { class: "report-cover-content" }, Dd = { class: "report-cover-date" }, jd = {
  class: "report-stats",
  "aria-label": "本期统计"
}, Fd = { class: "report-guide" }, Ld = { class: "report-domain" }, Bd = ["onClick"], Vd = ["id"], Hd = { class: "report-field-heading" }, Ud = { class: "prov" }, Kd = { class: "report-card-top" }, Gd = ["onClick"], Wd = ["data-bookmark", "aria-pressed", "aria-label", "onClick"], qd = {
  key: 0,
  class: "report-analysis"
}, zd = { class: "report-byline" }, Jd = ["aria-label", "onClick"], Yd = ["onClick"], Qd = {
  key: 0,
  class: "report-references"
}, Xd = ["onClick"], Zd = {
  key: 0,
  class: "prov"
}, eh = {
  key: 1,
  class: "prov"
}, Ip = {
  __name: "ReportReader",
  props: ["title", "period", "summary", "fields", "date", "wizard", "favorites", "evidenceIds", "sourceLine", "extra", "demo"],
  emits: ["open", "evidence", "bookmark"],
  setup(e) {
    const t = e, n = /* @__PURE__ */ oe(null), s = /* @__PURE__ */ oe(t.fields.map(() => 5)), r = [[t.summary.total, "收录事件"], [t.summary.withEvidence, "可查来源"], [t.summary.coveredFields, "覆盖栏目"]], o = t.summary.highlights.map((l) => {
      const c = t.fields.find((d) => d.cards.includes(l));
      return { card: l, label: [c.label, l.nature !== "事实" && l.nature].filter(Boolean).join(" · ") };
    }), i = Ce(() => {
      const l = /* @__PURE__ */ new Map();
      return { sections: t.fields.map((d, u) => d.cards.slice(0, s.value[u]).map((f) => {
        const p = f.issueDate ?? t.date, m = [...t.evidenceIds(f)].map((w) => {
          if (!l.has(w)) {
            const y = f.references?.find((E) => E.id === w)?.source ?? f.source;
            l.set(w, { id: w, card: f, number: l.size + 1, label: [y, f.title].filter(Boolean).join(" · ") });
          }
          return l.get(w);
        });
        return { card: f, date: p, citations: m, line: [t.sourceLine(f), "收录于 " + p].filter(Boolean).join(" · ") };
      })), references: [...l.values()] };
    });
    return sn(() => t.wizard.mount(n.value, t.fields)), Lt(() => t.wizard.clear()), (l, c) => (b(), _(K, null, [
      a("header", Nd, [
        a("div", Md, [
          a("h2", null, "生物医药" + A(e.title), 1),
          a("p", Dd, A(e.period.start.replaceAll("-", ".")) + " — " + A(e.period.end.replaceAll("-", ".")), 1),
          a("ul", jd, [
            (b(), _(K, null, ie(r, ([d, u]) => a("li", { key: u }, [
              a("strong", null, A(d.toLocaleString("zh-CN")), 1),
              a("span", null, A(u), 1)
            ])), 64))
          ])
        ]),
        c[0] || (c[0] = a("figure", { class: "report-photo" }, [
          a("img", {
            src: "./report-lab-blue.webp",
            alt: ""
          }),
          a("figcaption", { class: "report-cover-credit" }, [
            a("a", {
              class: "report-photo-credit",
              href: "https://commons.wikimedia.org/wiki/File:Biology_Lab_Equipment_(46805967884).jpg",
              target: "_blank",
              rel: "noopener noreferrer"
            }, "NIH NCATS / Daniel Soñé")
          ])
        ], -1))
      ]),
      a("section", Fd, [
        c[1] || (c[1] = a("h3", null, "本期导读", -1)),
        a("ul", null, [
          (b(!0), _(K, null, ie(Y(o), ({ card: d, label: u }) => (b(), _("li", {
            key: d.id
          }, [
            a("span", Ld, A(u), 1),
            a("button", {
              class: "report-card-title",
              onClick: (f) => l.$emit("open", d)
            }, A(d.title), 9, Bd)
          ]))), 128))
        ])
      ]),
      Ye(l.$slots, "notice"),
      a("article", {
        ref_key: "paper",
        ref: n,
        class: "card report-manuscript"
      }, [
        (b(!0), _(K, null, ie(e.fields, (d, u) => (b(), _("section", {
          key: d.key,
          id: "report-section-" + d.key,
          class: "report-field",
          tabindex: "-1"
        }, [
          a("header", Hd, [
            a("h2", null, A(d.label), 1),
            a("span", Ud, A(d.cards.length) + " 条", 1)
          ]),
          (b(!0), _(K, null, ie(i.value.sections[u], ({ card: f, date: p, citations: m, line: w }) => (b(), _("section", {
            key: f.id,
            class: "report-passage"
          }, [
            a("div", Kd, [
              a("h3", null, [
                a("button", {
                  class: "report-card-title",
                  onClick: (y) => l.$emit("open", f)
                }, A(f.title), 9, Gd)
              ]),
              a("button", {
                class: "bookmark",
                "data-bookmark": f.id,
                "aria-pressed": e.favorites.has(f.id),
                "aria-label": e.favorites.has(f.id) ? "取消收藏" : "收藏情报",
                onClick: (y) => l.$emit("bookmark", f, p)
              }, [...c[2] || (c[2] = [
                a("svg", {
                  viewBox: "0 0 16 16",
                  "aria-hidden": "true"
                }, [
                  a("path", { d: "M4 2.5h8v11l-4-2.8-4 2.8z" })
                ], -1)
              ])], 8, Wd)
            ]),
            f.summary ? (b(), _("p", qd, A(f.summary), 1)) : te("", !0),
            a("div", zd, [
              Ye(l.$slots, "badges", { card: f }),
              a("span", null, A(w), 1),
              (b(!0), _(K, null, ie(m, (y) => (b(), _("button", {
                key: y.id,
                class: "askcite",
                "aria-label": "查看参考文献 " + y.number,
                onClick: (E) => l.$emit("evidence", y.id, f)
              }, "[" + A(y.number) + "]", 9, Jd))), 128))
            ])
          ]))), 128)),
          s.value[u] < d.cards.length ? (b(), _("button", {
            key: 0,
            class: "report-more",
            onClick: (f) => s.value[u] += 20
          }, "查看更多" + A(d.label) + "资讯（剩余 " + A(d.cards.length - s.value[u]) + " 条）", 9, Yd)) : te("", !0)
        ], 8, Vd))), 128)),
        i.value.references.length ? (b(), _("details", Qd, [
          c[3] || (c[3] = a("summary", null, "参考文献与原件", -1)),
          a("ol", null, [
            (b(!0), _(K, null, ie(i.value.references, (d) => (b(), _("li", {
              key: d.id
            }, [
              a("button", {
                class: "report-card-title",
                onClick: (u) => l.$emit("evidence", d.id, d.card)
              }, A(d.label), 9, Xd)
            ]))), 128))
          ])
        ])) : te("", !0)
      ], 512),
      e.extra ? (b(), _("p", Zd, "另有 " + A(e.extra) + " 条待归入上述领域。", 1)) : te("", !0),
      e.demo ? (b(), _("p", eh, "联调样例 · 来源于业务截图和移动端离线材料，期次与证据编号仅用于演示。")) : te("", !0)
    ], 64));
  }
}, th = { class: "card report-journal" }, nh = { class: "report-journal-header" }, sh = { class: "report-journal-period" }, rh = { class: "report-journal-actions" }, oh = ["href"], ih = ["href", "download"], lh = ["aria-busy"], ah = ["src", "title"], ch = {
  key: 1,
  role: "status",
  class: "callout"
}, uh = {
  key: 2,
  class: "loading-status",
  role: "status"
}, Np = {
  __name: "JournalReader",
  props: ["issue", "fetchPdf"],
  setup(e) {
    const t = e, n = /* @__PURE__ */ oe(""), s = /* @__PURE__ */ oe(""), r = /* @__PURE__ */ oe(0);
    return Rt([() => t.issue.id, r], async ([o], i, l) => {
      const c = new AbortController();
      s.value = "", n.value = "";
      let d;
      l(() => {
        c.abort(), d && URL.revokeObjectURL(d);
      });
      try {
        const u = await t.fetchPdf(o, c.signal);
        c.signal.aborted || (n.value = d = URL.createObjectURL(u));
      } catch (u) {
        c.signal.aborted || (s.value = u.message || "月刊加载失败");
      }
    }, { immediate: !0 }), (o, i) => (b(), _("section", th, [
      a("header", nh, [
        a("div", null, [
          a("p", sh, A(e.issue.month.slice(0, 4)) + " 年 " + A(Number(e.issue.month.slice(5))) + " 月", 1),
          a("h2", null, A(e.issue.title), 1)
        ]),
        a("div", rh, [
          n.value ? (b(), _(K, { key: 0 }, [
            a("a", {
              class: "btn",
              href: n.value,
              target: "_blank",
              rel: "noopener noreferrer"
            }, "在新标签页打开 PDF", 8, oh),
            a("a", {
              class: "btn",
              href: n.value,
              download: e.issue.id + ".pdf"
            }, "下载 PDF", 8, ih)
          ], 64)) : te("", !0)
        ])
      ]),
      a("div", {
        class: "report-journal-viewer",
        "aria-busy": !n.value && !s.value
      }, [
        n.value ? (b(), _("iframe", {
          key: 0,
          class: "report-pdf-reader",
          src: n.value,
          title: e.issue.title + " PDF 阅读器"
        }, null, 8, ah)) : s.value ? (b(), _("div", ch, [
          a("p", null, A(s.value), 1),
          a("button", {
            class: "btn",
            onClick: i[0] || (i[0] = (l) => r.value++)
          }, "重试")
        ])) : (b(), _("div", uh, "正在加载月刊 PDF…"))
      ], 8, lh)
    ]));
  }
}, fh = ["data-journal", "aria-current", "onClick"], dh = ["data-month", "data-mode", "open"], hh = { class: "report-history-month" }, ph = { class: "report-history-count" }, gh = { class: "report-history-issues" }, mh = ["data-period", "aria-label", "aria-current", "onClick"], Mp = {
  __name: "ReportHistory",
  props: ["groups", "mode", "journals", "selected"],
  emits: ["select"],
  setup(e) {
    return (t, n) => (b(), _(K, null, [
      (b(!0), _(K, null, ie(e.journals, (s) => (b(), _("button", {
        key: s.id,
        class: "report-nav-item",
        "data-journal": s.id,
        "aria-current": e.selected === s.id ? "date" : void 0,
        onClick: (r) => t.$emit("select", s)
      }, A(s.month) + " · " + A(s.title), 9, fh))), 128)),
      (b(!0), _(K, null, ie(e.groups, (s) => (b(), _("details", {
        key: e.mode + s.month,
        class: "report-history-group",
        "data-month": s.month,
        "data-mode": e.mode,
        open: s.open
      }, [
        a("summary", hh, [
          a("span", null, A(s.label), 1),
          a("span", ph, A(s.items.length) + " 期", 1)
        ]),
        a("div", gh, [
          (b(!0), _(K, null, ie(s.items, (r) => (b(), _("button", {
            key: r.start,
            class: "report-nav-item",
            "data-period": r.start,
            "aria-label": r.caption,
            "aria-current": r.current ? "date" : void 0,
            onClick: (o) => t.$emit("select", r.date)
          }, A(r.label), 9, mh))), 128))
        ])
      ], 8, dh))), 128))
    ], 64));
  }
}, vh = {
  class: "situation",
  "aria-labelledby": "situation-title"
}, bh = { class: "page-head" }, _h = {
  class: "pill",
  role: "group",
  "aria-label": "数据视图"
}, yh = ["aria-pressed", "onClick"], wh = {
  class: "source-status",
  id: "source-status"
}, kh = { class: "quiet" }, Dp = {
  __name: "SituationPage",
  props: ["assets", "mountCharts", "initialView", "connected", "refresh"],
  emits: ["viewChange"],
  setup(e, { emit: t }) {
    const n = e, s = t, r = ["1 类新药", "2 类药品", "FDA CDER", "复方药物"], o = /* @__PURE__ */ oe(null), i = /* @__PURE__ */ qo(null), l = /* @__PURE__ */ oe(n.initialView), c = n.assets.db.publication;
    let d;
    sn(async () => {
      i.value = o.value.attachShadow({ mode: "open" });
      const f = document.createElement("style");
      f.textContent = n.assets.css, i.value.append(f), await $t(), o.value && (d = n.mountCharts(i.value, n.assets), d.render(l.value));
    }), Lt(() => d?.dispose());
    function u(f) {
      !d || l.value === f || (d.render(f), l.value = f, s("viewChange", f));
    }
    return (f, p) => (b(), _(K, null, [
      a("div", {
        ref_key: "host",
        ref: o
      }, null, 512),
      i.value ? (b(), Cn(Ql, {
        key: 0,
        to: i.value
      }, [
        a("section", vh, [
          a("header", bh, [
            p[1] || (p[1] = a("h1", { id: "situation-title" }, "态势总览", -1)),
            a("div", _h, [
              (b(), _(K, null, ie(r, (m, w) => a("button", {
                key: m,
                type: "button",
                "aria-pressed": l.value === w,
                onClick: (y) => u(w)
              }, A(m), 9, yh)), 64))
            ])
          ]),
          a("div", wh, [
            a("span", kh, A(Y(c) ? "后台发布快照 · " + Y(c).date : e.connected ? "本地底表快照 · 当前网关未提供态势接口" : "本地底表快照"), 1),
            Y(c) ? (b(), _("button", {
              key: 0,
              type: "button",
              class: "subtle",
              onClick: p[0] || (p[0] = (m) => e.refresh())
            }, "刷新数据")) : te("", !0)
          ]),
          p[2] || (p[2] = a("div", { id: "content" }, null, -1)),
          p[3] || (p[3] = a("footer", {
            class: "coverage",
            id: "coverage"
          }, null, -1)),
          p[4] || (p[4] = a("dialog", {
            class: "dialog",
            id: "dialog",
            "aria-labelledby": "dialog-title"
          }, [
            a("div", { class: "panel-head" }, [
              a("h2", { id: "dialog-title" }),
              a("form", { method: "dialog" }, [
                a("button", { class: "subtle" }, "关闭")
              ])
            ]),
            a("div", { id: "dialog-content" })
          ], -1))
        ]),
        p[5] || (p[5] = a("div", {
          id: "chart-tip",
          class: "chart-tip",
          role: "tooltip",
          hidden: ""
        }, null, -1))
      ], 8, ["to"])) : te("", !0)
    ], 64));
  }
}, Ch = { class: "about-workflow-section" }, xh = { class: "about-flow" }, Eh = {
  class: "pilltab pilltab--slide about-case-selector",
  role: "group",
  "aria-label": "演示案例"
}, Sh = ["aria-pressed", "onClick"], Ah = { class: "about-case-report" }, Rh = { class: "about-case-actions" }, $h = ["data-step", "data-exploring"], Ph = ["aria-pressed", "onClick"], Th = { class: "evidence-flow-atlas-label" }, Oh = ["hidden"], Ih = { class: "evidence-flow-systems" }, Nh = ["data-active"], Mh = { class: "about-system-status" }, Dh = { class: "evidence-flow-note" }, jh = { class: "evidence-flow-static" }, jp = {
  __name: "AboutPage",
  props: ["flow", "drawer"],
  emits: ["report"],
  setup(e, { emit: t }) {
    const n = e, s = t, { systems: r, sources: o, streamLabels: i, sourceLevels: l, mechanismExample: c } = n.flow, d = /* @__PURE__ */ oe(), u = /* @__PURE__ */ oe(), f = /* @__PURE__ */ oe(), p = /* @__PURE__ */ oe(), m = /* @__PURE__ */ oe(!1), w = Ce(() => m.value ? n.flow.mechanismStages : n.flow.stages), y = /* @__PURE__ */ nn({
      step: 0,
      source: -1,
      hit: !1,
      systems: r.map(() => ({ active: !1, status: "待执行" }))
    }), E = Ce(() => y.source < 0 ? w.value[y.step] : o[y.source]), $ = new AbortController();
    let O;
    sn(() => {
      O = n.flow.mountFlow({
        stage: d.value,
        canvas: u.value,
        tooltip: f.value,
        drawer: n.drawer,
        signal: $.signal,
        state: y
      });
    }), Lt(() => $.abort());
    function V(j) {
      m.value !== j && (m.value = j, p.value.open = !1, O.restart(j));
    }
    function M(j) {
      p.value.open = !0, Array.from(p.value.querySelectorAll("details")).forEach((B, N) => {
        B.open = N === j;
      }), O.restart(m.value, j);
    }
    return (j, B) => (b(), _("section", Ch, [
      a("div", xh, [
        B[7] || (B[7] = a("h1", null, "发现重要变化，把依据交给研究员", -1)),
        a("div", Eh, [
          (b(), _(K, null, ie(["临床登记变更", "机制证据评估"], (N, F) => a("button", {
            key: N,
            "aria-pressed": m.value === !!F,
            onClick: (U) => V(!!F)
          }, A(N), 9, Sh)), 64))
        ]),
        a("article", Ah, [
          a("h2", null, A(m.value ? Y(c).title : "NCT07028268 预计完成日期推迟"), 1),
          a("p", null, A(m.value ? "样例显示相关性线索，材料仍不足以验证因果。" : "主要完成日期由 2025 年 12 月调整至 2026 年 12 月。登记未说明推迟原因。"), 1),
          a("div", Rh, [
            m.value ? (b(), _("button", {
              key: 0,
              class: "btn btn--accent",
              onClick: B[0] || (B[0] = (N) => s("report", "mechanism"))
            }, "查看声明与证据缺口")) : (b(), _(K, { key: 1 }, [
              a("button", {
                class: "btn btn--accent",
                onClick: B[1] || (B[1] = (N) => s("report"))
              }, "查看证据卷宗"),
              a("button", {
                class: "btn",
                onClick: B[2] || (B[2] = (N) => s("report", "trial-07028268-prior"))
              }, "上一版原件摘录"),
              a("button", {
                class: "btn",
                onClick: B[3] || (B[3] = (N) => s("report", "trial-07028268-current"))
              }, "当前版原件摘录")
            ], 64))
          ])
        ]),
        a("div", {
          ref_key: "stage",
          ref: d,
          class: "evidence-flow-stage",
          "data-step": y.step,
          "data-exploring": String(y.source >= 0)
        }, [
          a("canvas", {
            ref_key: "canvas",
            ref: u,
            class: "evidence-flow-canvas",
            "aria-hidden": "true"
          }, null, 512),
          (b(!0), _(K, null, ie(Y(o), ([N], F) => (b(), _("button", {
            key: N,
            class: "evidence-flow-input",
            style: rs({ top: Y(l)[F] * 100 + "%" }),
            "aria-pressed": y.source === F,
            onClick: (U) => M(F)
          }, A(N), 13, Ph))), 128)),
          a("span", Th, A(m.value ? "同一机制声明 · 演示样例" : "同一试验 · NCT07028268"), 1),
          a("div", {
            class: "evidence-flow-change",
            hidden: !y.hit
          }, [
            a("strong", null, A(m.value ? "评估机制证据" : "发现变更"), 1),
            a("span", null, A(m.value ? "有相关性线索 · 因果待验证" : "预计完成 2025-12 → 2026-12"), 1)
          ], 8, Oh),
          a("button", {
            class: "evidence-flow-result",
            "aria-label": "查看资讯卡与证据卷宗",
            onClick: B[4] || (B[4] = (N) => s("report", m.value ? "mechanism" : void 0))
          }, [...B[5] || (B[5] = [
            a("span", {
              class: "evidence-flow-card-icon",
              "aria-hidden": "true"
            }, [
              a("i"),
              a("i"),
              a("i")
            ], -1),
            a("span", { class: "evidence-flow-result-label" }, "资讯卡", -1)
          ])]),
          a("div", {
            ref_key: "tooltip",
            ref: f,
            class: "evidence-flow-tooltip",
            hidden: ""
          }, null, 512)
        ], 8, $h),
        a("div", Ih, [
          (b(!0), _(K, null, ie(Y(r), ([N, F], U) => (b(), _("div", {
            key: N,
            "data-active": String(y.systems[U].active)
          }, [
            a("strong", null, A(N), 1),
            a("span", null, A(F), 1),
            a("small", Mh, A(y.systems[U].status), 1)
          ], 8, Nh))), 128))
        ]),
        a("p", Dh, [
          a("strong", null, A(E.value[0]), 1),
          a("span", null, [
            qe(A(E.value[1]), 1),
            y.source >= 0 ? (b(), _(K, { key: 0 }, [
              qe(" 图中展示 " + A(Y(i)[y.source].length) + " 条采集通道。", 1)
            ], 64)) : te("", !0)
          ])
        ]),
        a("ol", jh, [
          (b(!0), _(K, null, ie(w.value, ([N, F]) => (b(), _("li", { key: N }, [
            a("strong", null, A(N), 1),
            a("p", null, A(F), 1)
          ]))), 128))
        ]),
        a("details", {
          ref_key: "directory",
          ref: p,
          class: "evidence-source-list"
        }, [
          B[6] || (B[6] = a("summary", null, "查看信息源", -1)),
          (b(!0), _(K, null, ie(Y(o), ([N], F) => (b(), _("details", { key: N }, [
            a("summary", null, A(N) + " · " + A(Y(i)[F].length) + " 条", 1),
            a("ul", null, [
              (b(!0), _(K, null, ie(Y(i)[F], (U) => (b(), _("li", { key: U }, A(U), 1))), 128))
            ])
          ]))), 128))
        ], 512)
      ])
    ]));
  }
}, Fh = ["src"], Lh = { class: "sitenav" }, Bh = { class: "sitenav__links" }, Vh = { class: "hero__inner" }, Hh = { class: "hero__glass" }, Uh = { class: "hero__meta" }, Kh = { class: "sect__t" }, Gh = ["title"], Wh = { class: "statband" }, qh = { class: "card" }, zh = { class: "big" }, Jh = ["data-n"], Yh = { "data-holding": "required_sources" }, Qh = { class: "card" }, Xh = { class: "big" }, Zh = ["data-n"], ep = { class: "card" }, tp = { class: "big" }, np = ["data-n"], sp = { class: "card" }, rp = { class: "big" }, op = ["data-n"], ip = {
  class: "grid g3",
  id: "homeDomains"
}, lp = { id: "homeEngines" }, ap = { class: "n" }, cp = { class: "r" }, up = { class: "d" }, Fp = {
  __name: "HomePage",
  props: ["active", "content", "gateway", "observe"],
  emits: ["enter"],
  setup(e) {
    const t = e, n = /* @__PURE__ */ oe({ reconciled_sources: 32, required_sources: 37, net_originals: 1170624, atlas_objects: 649587, cited_originals: 554207 }), s = /* @__PURE__ */ oe("2026-12-15"), r = /* @__PURE__ */ oe(!0), o = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai", dateStyle: "short" });
    let i;
    sn(() => {
      i = t.observe();
    }), Lt(() => i?.()), Rt(() => t.active, (d, u, f) => {
      if (!d) return;
      const p = new AbortController();
      let m = !1;
      async function w() {
        if (!(m || document.hidden || p.signal.aborted)) {
          m = !0;
          try {
            const { data: E } = await t.gateway.request("public/data-holdings", { authenticated: !1, signal: p.signal });
            if (p.signal.aborted) return;
            const $ = new Date(E?.as_of);
            if (!E?.as_of || !Number.isFinite($.getTime()) || Object.keys(n.value).some((O) => !Number.isSafeInteger(E[O]) || E[O] < 0)) {
              r.value = !0;
              return;
            }
            n.value = Object.fromEntries(Object.keys(n.value).map((O) => [O, E[O]])), s.value = o.format($), r.value = !1;
          } catch {
            p.signal.aborted || (r.value = !0);
          } finally {
            m = !1;
          }
        }
      }
      w();
      const y = setInterval(w, 3e5);
      document.addEventListener("visibilitychange", w, { signal: p.signal }), f(() => {
        clearInterval(y), p.abort();
      });
    }, { immediate: !0 });
    function l(d) {
      document.getElementById(d)?.scrollIntoView({ block: "start" });
    }
    function c(d) {
      if (d.pointerType === "touch") return;
      const u = d.target.closest(".card,.domcard,.engrow,.hero__glass");
      if (!u) return;
      const f = u.getBoundingClientRect();
      u.style.setProperty("--spot-x", d.clientX - f.left + "px"), u.style.setProperty("--spot-y", d.clientY - f.top + "px");
    }
    return (d, u) => (b(), _(K, null, [
      a("iframe", {
        class: "radar-background",
        src: e.active ? "./radar-background.html?embed=home&v=20261215-motion-restored" : void 0,
        title: "官网雷达背景",
        "aria-hidden": "true",
        tabindex: "-1"
      }, null, 8, Fh),
      a("nav", Lh, [
        u[5] || (u[5] = a("div", null, [
          a("svg", {
            class: "product-wordmark",
            role: "img",
            "aria-label": "BioRadar"
          }, [
            a("use", { href: "#bioradar-wordmark" })
          ]),
          a("span", { class: "sitenav__sub" }, "CHINA PHARMACEUTICAL UNIVERSITY THINK TANK")
        ], -1)),
        a("div", Bh, [
          a("button", {
            "data-scroll": "sec-inv",
            onClick: u[0] || (u[0] = (f) => l("sec-inv"))
          }, "数据底座"),
          a("button", {
            "data-scroll": "sec-pos",
            onClick: u[1] || (u[1] = (f) => l("sec-pos"))
          }, "系统功能"),
          a("button", {
            "data-scroll": "sec-dom",
            onClick: u[2] || (u[2] = (f) => l("sec-dom"))
          }, "六大领域"),
          a("button", {
            "data-scroll": "sec-eng",
            onClick: u[3] || (u[3] = (f) => l("sec-eng"))
          }, "五大引擎")
        ]),
        u[6] || (u[6] = Jn('<div class="sitenav__app" hidden><button type="button" class="sitenav__app-btn">获取APP</button><div class="sitenav__app-card"><img class="app-qr" alt="BioRadar APP 二维码"><span class="app-qr__label">扫码下载 BioRadar APP</span></div></div>', 1))
      ]),
      a("header", {
        onPointermove: c,
        class: "hero hero--radar"
      }, [
        a("div", Vh, [
          a("div", Hh, [
            u[7] || (u[7] = a("div", { class: "eyebrow" }, "中国药科大学智库 · BioRadar", -1)),
            u[8] || (u[8] = a("h1", null, [
              qe("追踪生物医药动态，"),
              a("br"),
              qe("查阅原始资料")
            ], -1)),
            u[9] || (u[9] = a("p", { class: "hero__sub" }, "关注临床试验、药品审评和公司公告的变化。打开情报卡，可查看出处和已保存的原文。", -1)),
            a("div", Uh, [
              a("button", {
                class: "btn btn--accent enter-system",
                "data-go": "#/login",
                onClick: u[4] || (u[4] = (f) => d.$emit("enter"))
              }, "进入系统")
            ])
          ])
        ])
      ], 32),
      a("section", {
        onPointermove: c,
        class: "sect",
        id: "sec-inv"
      }, [
        a("div", Kh, [
          u[10] || (u[10] = a("h2", null, "数据底座", -1)),
          a("span", {
            class: "en",
            id: "home-holdings-as-of",
            title: r.value ? "最近可用快照" : void 0
          }, A(s.value) + " Fabric 实库核查", 9, Gh)
        ]),
        a("div", Wh, [
          a("div", qh, [
            u[12] || (u[12] = a("div", { class: "card__lbl" }, "数据来源核对进度", -1)),
            a("div", zh, [
              a("span", {
                class: "cu",
                "data-n": n.value.reconciled_sources,
                "data-holding": "reconciled_sources"
              }, A(n.value.reconciled_sources.toLocaleString("en-US")), 9, Jh),
              u[11] || (u[11] = qe(" / ", -1)),
              a("span", Yh, A(n.value.required_sources.toLocaleString("en-US")), 1)
            ]),
            u[13] || (u[13] = a("p", null, "数字依次为与来源网站核对一致的采集入口数、必须采集的入口总数。", -1))
          ]),
          a("div", Qh, [
            u[14] || (u[14] = a("div", { class: "card__lbl" }, "去重后的原始资料", -1)),
            a("div", Xh, [
              a("span", {
                class: "cu",
                "data-n": n.value.net_originals,
                "data-holding": "net_originals"
              }, A(n.value.net_originals.toLocaleString("en-US")), 9, Zh)
            ]),
            u[15] || (u[15] = a("p", null, "只统计现行主文档。同一资料经不同方式采集时只算一份，附件和旧版单独统计。", -1))
          ]),
          a("div", ep, [
            u[16] || (u[16] = a("div", { class: "card__lbl" }, "研究档案", -1)),
            a("div", tp, [
              a("span", {
                class: "cu",
                "data-n": n.value.atlas_objects,
                "data-holding": "atlas_objects"
              }, A(n.value.atlas_objects.toLocaleString("en-US")), 9, np)
            ]),
            u[17] || (u[17] = a("p", null, "包括临床试验、药品审评受理号、药物、机构和疾病五类档案。", -1))
          ]),
          a("div", sp, [
            u[18] || (u[18] = a("div", { class: "card__lbl" }, "档案引用的原始资料", -1)),
            a("div", rp, [
              a("span", {
                class: "cu",
                "data-n": n.value.cited_originals,
                "data-holding": "cited_originals"
              }, A(n.value.cited_originals.toLocaleString("en-US")), 9, op)
            ]),
            u[19] || (u[19] = a("p", null, "统计研究档案引用了多少份原始资料，同一份资料的多个版本合计为一份。", -1))
          ])
        ])
      ], 32),
      a("section", {
        onPointermove: c,
        class: "sect",
        id: "sec-pos"
      }, [...u[20] || (u[20] = [
        Jn('<div class="sect__t"><h2>系统功能</h2></div><p class="position-detail">可以按药物、试验、药品审评受理号或机构查找资料。</p><div class="grid g3"><div class="card card--accent"><div class="card__lbl">看到了哪些变化</div><p>浏览试验登记变更、监管名单新增等已发布动态。</p></div><div class="card card--accent"><div class="card__lbl">到哪里看原文</div><p>从情报卡查看出处和原文摘录。有前后版本时，可以核对具体改动。</p></div><div class="card card--accent"><div class="card__lbl">资料核对到哪一步</div><p>查看情报已有的核验状态，以及重点数据来源的核对进度。</p></div></div>', 3)
      ])], 32),
      a("section", {
        onPointermove: c,
        class: "sect",
        id: "sec-dom"
      }, [
        u[21] || (u[21] = a("div", { class: "sect__t" }, [
          a("h2", null, "六大领域")
        ], -1)),
        a("div", ip, [
          (b(!0), _(K, null, ie(e.content.domains, (f) => (b(), _("article", {
            key: f.name,
            class: "domcard"
          }, [
            a("h3", null, A(f.name), 1),
            a("p", null, A(f.theme), 1)
          ]))), 128))
        ])
      ], 32),
      a("section", {
        onPointermove: c,
        class: "sect",
        id: "sec-eng"
      }, [
        u[22] || (u[22] = a("div", { class: "sect__t" }, [
          a("h2", null, "五大引擎")
        ], -1)),
        a("div", lp, [
          (b(!0), _(K, null, ie(e.content.engines, ([f, p, m]) => (b(), _("article", {
            key: f,
            class: "engrow"
          }, [
            a("span", ap, A(f), 1),
            a("span", cp, A(p), 1),
            a("span", up, A(m), 1)
          ]))), 128))
        ])
      ], 32),
      u[23] || (u[23] = a("footer", { class: "sitefoot" }, " BioRadar · 中国药科大学智库 ", -1))
    ], 64));
  }
}, fp = { class: "login" }, dp = { class: "login__panel" }, hp = ["hidden", "disabled"], pp = {
  class: "field",
  id: "fAccount"
}, gp = ["disabled"], mp = {
  class: "field",
  id: "fPassword"
}, vp = ["disabled", "type"], bp = ["aria-pressed"], _p = ["disabled"], yp = {
  class: "login__note",
  id: "loginStatus",
  role: "status"
}, Lp = {
  __name: "LoginPage",
  props: ["active", "demo", "gateway", "campus", "motion"],
  emits: ["success"],
  setup(e, { emit: t }) {
    const n = e, s = t, r = /* @__PURE__ */ oe(""), o = /* @__PURE__ */ oe(""), i = /* @__PURE__ */ oe(""), l = /* @__PURE__ */ oe(!1), c = /* @__PURE__ */ oe(!1), d = /* @__PURE__ */ oe(), u = /* @__PURE__ */ oe(), f = /* @__PURE__ */ oe();
    let p, m;
    sn(() => {
      m = n.motion();
    }), Lt(() => m?.dispose?.()), Rt(() => n.active, (y, E, $) => {
      if (m?.(y), !y) return;
      const O = requestAnimationFrame(() => {
        (n.demo ? d.value : n.campus ? u.value : f.value)?.focus();
      });
      $(() => {
        cancelAnimationFrame(O), p?.abort(), p = void 0, l.value = c.value = !1, o.value = i.value = "";
      });
    }, { flush: "post" });
    async function w(y) {
      if (l.value || !n.active) return;
      if (n.demo) return s("success");
      if (!y && (!r.value.trim() || !o.value)) return;
      const E = p = new AbortController();
      l.value = !0;
      try {
        if (y) {
          o.value = "", i.value = "请在学校认证窗口中完成登录。";
          const $ = await n.campus(E.signal);
          E.signal.throwIfAborted(), i.value = "正在验证校园身份…", await n.gateway.loginSchool($, E.signal);
        } else
          i.value = "正在登录…", await n.gateway.login(r.value.trim(), o.value, E.signal);
        if (E.signal.aborted) return;
        o.value = i.value = "", s("success");
      } catch ($) {
        E.signal.aborted || (i.value = !y && $.status === 404 && $.message.includes("身份网关") ? n.campus ? "请使用校园统一身份认证登录。" : "此网关由统一身份认证管理。当前网页尚未配置校园认证入口，请联系管理员。" : $.message);
      } finally {
        p === E && (l.value = !1);
      }
    }
    return (y, E) => (b(), _("div", fp, [
      E[10] || (E[10] = a("div", { class: "login__brand login__brand--logo" }, [
        a("canvas", {
          class: "login__space",
          "aria-hidden": "true"
        }),
        a("svg", {
          class: "login__logo",
          viewBox: "-5 -6 356 74",
          role: "img",
          "aria-label": "BioRadar"
        }, [
          a("defs", null, [
            a("filter", {
              id: "login-wave-soft-edge",
              x: "-30%",
              y: "-30%",
              width: "160%",
              height: "160%"
            }, [
              a("feGaussianBlur", { stdDeviation: "1.6" })
            ]),
            a("radialGradient", { id: "login-radar-light" }, [
              a("stop", {
                offset: "0",
                "stop-color": "#ffad7b",
                "stop-opacity": ".44"
              }),
              a("stop", {
                offset: ".42",
                "stop-color": "#ff8a50",
                "stop-opacity": ".31"
              }),
              a("stop", {
                offset: ".73",
                "stop-color": "#eb4425",
                "stop-opacity": ".12"
              }),
              a("stop", {
                offset: "1",
                "stop-color": "#eb4425",
                "stop-opacity": "0"
              })
            ]),
            a("radialGradient", { id: "login-signal-halo" }, [
              a("stop", {
                offset: "0",
                "stop-color": "#ffff00",
                "stop-opacity": ".62"
              }),
              a("stop", {
                offset: "1",
                "stop-color": "#ffff00",
                "stop-opacity": "0"
              })
            ])
          ]),
          a("g", {
            class: "login__logo-motion login__logo-waves",
            "aria-hidden": "true"
          }, [
            a("circle", {
              cx: "88",
              cy: "38.5",
              r: "9",
              fill: "url(#login-radar-light)",
              opacity: ".58"
            }, [
              a("animate", {
                attributeName: "r",
                values: "9;235",
                dur: "5.4s",
                repeatCount: "indefinite"
              }),
              a("animate", {
                attributeName: "opacity",
                values: ".58;.22;0",
                keyTimes: "0;.39;1",
                dur: "5.4s",
                repeatCount: "indefinite"
              })
            ]),
            a("circle", {
              cx: "88",
              cy: "38.5",
              r: "9",
              fill: "url(#login-radar-light)",
              opacity: "0"
            }, [
              a("animate", {
                attributeName: "r",
                values: "9;235",
                begin: "2.7s",
                dur: "5.4s",
                repeatCount: "indefinite"
              }),
              a("animate", {
                attributeName: "opacity",
                values: ".58;.22;0",
                keyTimes: "0;.39;1",
                begin: "2.7s",
                dur: "5.4s",
                repeatCount: "indefinite"
              })
            ]),
            a("g", {
              fill: "none",
              stroke: "#F98D61",
              "stroke-width": "2.6",
              filter: "url(#login-wave-soft-edge)"
            }, [
              a("circle", {
                cx: "88",
                cy: "38.5",
                r: "8",
                opacity: ".72"
              }, [
                a("animate", {
                  attributeName: "r",
                  values: "8;220",
                  dur: "5.4s",
                  repeatCount: "indefinite"
                }),
                a("animate", {
                  attributeName: "opacity",
                  values: ".72;.25;0",
                  keyTimes: "0;.36;1",
                  dur: "5.4s",
                  repeatCount: "indefinite"
                })
              ]),
              a("circle", {
                cx: "88",
                cy: "38.5",
                r: "8",
                opacity: "0"
              }, [
                a("animate", {
                  attributeName: "r",
                  values: "8;220",
                  begin: "2.7s",
                  dur: "5.4s",
                  repeatCount: "indefinite"
                }),
                a("animate", {
                  attributeName: "opacity",
                  values: ".72;.25;0",
                  keyTimes: "0;.36;1",
                  begin: "2.7s",
                  dur: "5.4s",
                  repeatCount: "indefinite"
                })
              ])
            ])
          ]),
          a("use", {
            href: "#bioradar-wordmark",
            x: "-5",
            y: "-6",
            width: "356",
            height: "74"
          }),
          a("g", {
            class: "login__logo-motion",
            "aria-hidden": "true"
          }, [
            a("g", null, [
              a("path", {
                d: "M88 38.5 101 24.85",
                fill: "none",
                stroke: "#FF774B",
                "stroke-width": "2.7",
                "stroke-linecap": "round"
              }),
              a("animateTransform", {
                attributeName: "transform",
                type: "rotate",
                from: "-90 88 38.5",
                to: "270 88 38.5",
                dur: "8s",
                repeatCount: "indefinite"
              })
            ]),
            a("g", { opacity: "0" }, [
              a("circle", {
                cx: "55",
                cy: "9",
                r: "11.5",
                fill: "url(#login-signal-halo)"
              }),
              a("circle", {
                cx: "55",
                cy: "9",
                r: "5.2",
                fill: "#FFFF66"
              }),
              a("animate", {
                attributeName: "opacity",
                values: "0;1;0;0",
                keyTimes: "0;.025;.24;1",
                begin: "0.924s",
                dur: "2.7s",
                repeatCount: "indefinite"
              })
            ])
          ])
        ])
      ], -1)),
      a("div", dp, [
        E[7] || (E[7] = a("h2", null, "登录", -1)),
        E[8] || (E[8] = a("p", { class: "login__intro" }, "进入 BioRadar 工作台", -1)),
        a("form", {
          class: "login__form",
          id: "loginForm",
          onSubmit: E[4] || (E[4] = ur(($) => w(!1), ["prevent"]))
        }, [
          a("button", {
            type: "button",
            id: "campusLogin",
            class: "btn",
            hidden: !e.campus,
            disabled: l.value,
            onClick: E[0] || (E[0] = ($) => w(!0)),
            ref_key: "school",
            ref: u
          }, "校园统一身份认证", 8, hp),
          a("div", pp, [
            E[5] || (E[5] = a("label", { for: "inAccount" }, "账号", -1)),
            Gn(a("input", {
              id: "inAccount",
              ref_key: "accountInput",
              ref: f,
              "onUpdate:modelValue": E[1] || (E[1] = ($) => r.value = $),
              disabled: e.demo,
              required: "",
              type: "text",
              autocomplete: "username"
            }, null, 8, gp), [
              [Qn, r.value]
            ])
          ]),
          a("div", mp, [
            E[6] || (E[6] = a("label", { for: "inPassword" }, "密码", -1)),
            Gn(a("input", {
              id: "inPassword",
              "onUpdate:modelValue": E[2] || (E[2] = ($) => o.value = $),
              disabled: e.demo,
              required: "",
              type: c.value ? "text" : "password",
              autocomplete: "current-password"
            }, null, 8, vp), [
              [wc, o.value]
            ]),
            a("button", {
              type: "button",
              class: "peek",
              id: "peekBtn",
              "aria-label": "显示或隐藏密码",
              "aria-pressed": c.value,
              onClick: E[3] || (E[3] = ($) => c.value = !c.value)
            }, A(c.value ? "隐藏" : "显示"), 9, bp)
          ]),
          a("button", {
            class: "btn btn--accent",
            id: "loginBtn",
            type: "submit",
            ref_key: "enter",
            ref: d,
            disabled: l.value
          }, A(e.demo ? "进入演示" : "登 录"), 9, _p),
          a("p", yp, A(i.value), 1)
        ], 32),
        E[9] || (E[9] = a("p", { class: "login__back" }, [
          a("a", { href: "#/home" }, "← 返回官网主页")
        ], -1))
      ])
    ]));
  }
}, Bp = $c(), Vp = /* @__PURE__ */ Hi("calendar", {
  state: () => ({ month: null, day: "", type: "", gridOpen: !1 })
});
function Hp() {
  const e = {
    home: "/home",
    login: "/login",
    ask: "/app/pulse/ask",
    column: "/app/pulse/column/:column",
    article: "/app/pulse/:article",
    research: "/app/topics/research/:research",
    radar: "/app/radar/:board",
    module: "/app/:page",
    fallback: "/:pathMatch(.*)*"
  };
  return Bu({
    history: _u(),
    routes: Object.entries(e).map(([t, n]) => ({ name: t, path: n, component: { render: () => null } }))
  });
}
export {
  jp as AboutPage,
  Rp as ArticleReader,
  Pp as AskComposer,
  Cp as CalendarFilters,
  Ap as EvidenceList,
  Op as FavoritesPage,
  K as Fragment,
  Fp as HomePage,
  Np as JournalReader,
  Lp as LoginPage,
  Ep as NewsCard,
  Sp as NewsTimeline,
  $p as PortalColumns,
  Mp as ReportHistory,
  Ip as ReportReader,
  Dp as SituationPage,
  Tp as TopicEditorial,
  xp as WorkbenchLayout,
  Ce as computed,
  kp as createApp,
  Hp as createWebRouter,
  Ni as h,
  xn as isVNode,
  $t as nextTick,
  Lt as onBeforeUnmount,
  sn as onMounted,
  Bp as pinia,
  Uu as radarBoards,
  nn as reactive,
  oe as ref,
  wp as render,
  qo as shallowRef,
  Vp as useCalendar,
  gs as useNavigation
};

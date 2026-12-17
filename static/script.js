// ============================================
// CARREC - page scripts (homepage hero, search thread, result cards)
// ============================================
// The /predict response is unchanged; everything buyer-facing (match labels, plain-English
// reasons, price formatting) is a presentation mapping done here.

// --- small helpers ---
function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

// same rule as services.new_car_service.safe_slug: "Maruti Suzuki" -> "maruti-suzuki"
function slug(value) {
    return String(value).toLowerCase().replace(/ /g, "-");
}

function trimNumber(n, digits = 2) {
    return String(Number(n.toFixed(digits)));
}

// 894000 -> "₹8.94 lakh", 12500000 -> "₹1.25 crore"
function formatPrice(num) {
    if (!num || isNaN(num)) return "Price not listed";
    num = Number(num);
    if (num >= 1e7) return `₹${trimNumber(num / 1e7)} crore`;
    if (num >= 1e5) return `₹${trimNumber(num / 1e5)} lakh`;
    return "₹" + Math.round(num).toLocaleString("en-IN");
}

// short form for sentences: 310000 -> "₹3.1L"
function formatBudget(num) {
    num = Number(num);
    if (num >= 1e7) return `₹${trimNumber(num / 1e7)}Cr`;
    return `₹${trimNumber(num / 1e5, 1)}L`;
}

const ICONS = {
    check: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 10.5l3.5 3.5 7.5-8"/></svg>',
    star: '<svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d="M10 1.8l2.5 5.3 5.7.7-4.2 4 1.1 5.7L10 14.7l-5.1 2.8 1.1-5.7-4.2-4 5.7-.7z"/></svg>',
    chevron: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 8l5 5 5-5"/></svg>',
    info: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="10" cy="10" r="7.5"/><path d="M10 9v4.5M10 6.3v.2"/></svg>',
    plus: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M10 4.5v11M4.5 10h11"/></svg>',
    external: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 4.5H5a1.5 1.5 0 0 0-1.5 1.5v9A1.5 1.5 0 0 0 5 16.5h9a1.5 1.5 0 0 0 1.5-1.5v-3M11.5 3.5h5v5M16.5 3.5L9 11"/></svg>',
    arrow: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10h12M11 5l5 5-5 5"/></svg>',
    close: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/></svg>',
    alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.2v.3"/></svg>'
};

// --- match label ---
// r = score / max(top score in this result set, 30), the same normalisation the old % ring used.
// Thresholds picked from the 187 results of the 28 tests/test_predict_kb.py queries:
// r >= 0.90 -> Great (75 results), r >= 0.70 -> Good (81), else Fair (31).
const MATCH_GREAT = 0.9;
const MATCH_GOOD = 0.7;

function matchLevel(score, topScore) {
    const r = (Number(score) || 0) / Math.max(topScore, 30);
    if (r >= MATCH_GREAT) return { key: "great", label: "Great match" };
    if (r >= MATCH_GOOD) return { key: "good", label: "Good match" };
    return { key: "fair", label: "Fair match" };
}

// --- reasons: only things the card doesn't already say ---
// Priority: budget headroom > standouts within this result set > safety (only when no safety chip)
// > notable extras the user didn't ask for. Never body type, fuel, gearbox or a feature shown as a
// chip; the server's match_reasons mostly echo the query, so they aren't used. No filler.
const FEATURE_LABELS = {
    sunroof: "Sunroof",
    adas: "ADAS",
    camera_360: "360° camera",
    ventilated_seats: "Ventilated seats",
    cruise_control: "Cruise control",
    wireless_charging: "Wireless charging",
    heads_up_display: "Heads-up display",
    android_auto: "Android Auto",
    apple_carplay: "Apple CarPlay"
};
const NO_RATING_LABEL = "No crash-test rating on record";
const MAX_REASONS = 4;
const RIGHT_AT_BUDGET = 25000;   // within ₹25k of the user's max reads as "right at" it
const MIN_FOR_STANDOUTS = 3;     // "…here" comparisons need at least this many results
// values this close to the best count as a tie; 2 tied cars both get the label, 3+ nobody does
const TIE = { price: 10000, kmpl: 0.1, kmkg: 0.1, range: 5, power: 1, boot: 5, airbags: 0 };

function isElectric(car) { return /electric/i.test(car.Fuel_Type || ""); }
function isCng(car) { return /cng/i.test(car.Fuel_Type || ""); }

// The efficiency figure a card shows, in the car's own unit, so comparisons are like with like:
// { kind: "range" | "kmkg" | "kmpl", value, label, text }. A CNG car is only ever shown and compared
// by km/kg: the KB's kmpl cell on CNG rows holds the CNG-cycle figure, so it is never shown as kmpl.
function efficiency(car) {
    if (isElectric(car)) {
        const v = Number(car.ev_range_km) || null;
        return { kind: "range", value: v, label: "Range", text: v ? `${v} km` : null };
    }
    if (isCng(car)) {
        const v = Number(car.mileage_km_per_kg) || null;
        return v
            ? { kind: "kmkg", value: v, label: "Mileage", text: `${trimNumber(v, 1)} km/kg (CNG)` }
            : { kind: "kmkg", value: null, label: "CNG mileage", text: null };
    }
    const v = Number(car.ARAI_Certified_Mileage) || null;
    return { kind: "kmpl", value: v, label: "Mileage", text: v ? `${trimNumber(v, 1)} kmpl` : null };
}

function budgetReason(car, intent) {
    const max = intent && intent.budget && intent.budget.max;
    const price = Number(car["Ex-Showroom_Price"]);
    if (!max || !price) return null;
    const headroom = max - price;
    if (Math.abs(headroom) <= RIGHT_AT_BUDGET) return "Right at your budget";
    if (headroom > 0) return `${formatBudget(headroom)} under your budget`;
    return null;
}

// The cars that lead `recs` on value(car), with ties within `tol`: [] when fewer than 2 cars have a
// value, when 3+ cars tie for the lead, or when every compared car ties (nothing stands out).
function leaders(recs, value, higherIsBetter, tol) {
    const known = recs.filter(r => value(r) != null);
    if (known.length < 2) return [];
    const vals = known.map(value);
    const best = higherIsBetter ? Math.max(...vals) : Math.min(...vals);
    const top = known.filter(r => Math.abs(value(r) - best) <= tol + 1e-9);
    return top.length >= 3 || top.length === known.length ? [] : top;
}

function standoutReasons(car, recs) {
    if (recs.length < MIN_FOR_STANDOUTS) return [];
    const num = key => r => (Number(r[key]) || null);
    const out = [];
    if (leaders(recs, num("Ex-Showroom_Price"), false, TIE.price).includes(car)) out.push("Lowest price here");
    const eff = efficiency(car);
    const sameKind = recs.filter(r => efficiency(r).kind === eff.kind);
    if (leaders(sameKind, r => efficiency(r).value, true, TIE[eff.kind]).includes(car)) {
        out.push(eff.kind === "range" ? `Longest range here (${eff.text})` : `Best mileage here (${eff.text})`);
    }
    const power = r => Number(r.power_bhp ?? r.Power) || null;
    if (leaders(recs, power, true, TIE.power).includes(car)) out.push(`Most powerful here (${Math.round(power(car))} bhp)`);
    if (leaders(recs, num("boot_space_litres"), true, TIE.boot).includes(car)) out.push(`Biggest boot here (${car.boot_space_litres} L)`);
    if (leaders(recs, num("airbags"), true, TIE.airbags).includes(car)) out.push(`Most airbags here (${car.airbags})`);
    return out;
}

// "6 airbags" only when it sets the car apart: it has the highest airbag count here and fewer than
// half of the cards share that count (and the user didn't ask about airbags)
function extraReasons(car, recs, intent, already) {
    const out = [];
    const bags = recs.map(r => Number(r.airbags) || 0);
    const most = Math.max(...bags);
    const sharing = bags.filter(b => b === most).length;
    if (!(intent && intent.min_airbags) && most > 0 && Number(car.airbags) === most && sharing < recs.length / 2
        && !already.some(r => /airbags/i.test(r))) {
        out.push(`${car.airbags} airbags`);
    }
    return out;
}

function buyerReasons(car, recs, intent, chipTexts) {
    const chips = chipTexts.map(t => t.toLowerCase());
    const out = [];
    const add = r => {
        if (!r) return;
        const low = r.toLowerCase();
        if (out.some(o => o.toLowerCase() === low)) return;
        if (chips.some(c => c.includes(low) || low.includes(c))) return;  // the chip already says it
        out.push(r);
    };
    add(budgetReason(car, intent));
    standoutReasons(car, recs).forEach(add);
    if (car.safety && car.safety.stars_adult && !chips.some(c => /ncap|crash/.test(c))) {
        add(`${car.safety.stars_adult}★ ${car.safety.testing_body || "crash-test"}`);
    }
    extraReasons(car, recs, intent, out).forEach(add);
    return out.slice(0, MAX_REASONS);
}

// --- chips under a card: features / safety / unverified ---
function chipList(car) {
    const chips = [];

    (car.matched_features || []).forEach(f => chips.push({ text: FEATURE_LABELS[f] || f, kind: "feature", icon: ICONS.check }));

    if (car.safety) {
        const year = car.safety.year ? ` (${car.safety.year})` : "";
        chips.push({ text: `${car.safety.stars_adult}-star ${car.safety.testing_body}${year}`, kind: "safety", icon: ICONS.star });
    } else if ("safety" in car) {
        chips.push({ text: NO_RATING_LABEL, kind: "unverified", icon: ICONS.info });
    }

    (car.unverified || [])
        .filter(u => !(u === NO_RATING_LABEL && "safety" in car && !car.safety))  // already shown above
        .forEach(u => chips.push({ text: u, kind: "unverified", icon: ICONS.info }));

    if (car.matching_variant_count) {
        const n = car.matching_variant_count;
        chips.push({ text: `${n} matching variant${n === 1 ? "" : "s"}`, kind: "plain", icon: "" });
    }

    return chips;
}

function buildExtraChips(chips) {
    return chips.map(c => `<li class="tag tag--${c.kind}">${c.icon}<span>${escapeHtml(c.text)}</span></li>`).join("");
}

// --- banners, hints, toolbar ---
function buildUnsupportedBanner(data) {
    if (!data.unsupported_terms || !data.unsupported_terms.length) return "";
    const brands = data.unsupported_terms.join(", ");
    if (data.recommendations && data.recommendations.length) {
        // the brand part was ignored and the rest of the search ran: say what the list is based on instead
        const asked = understoodChips(data).chips.filter(c => c.kind === "ask").map(c => c.text);
        let instead = "Showing general picks instead.";
        if (asked.length === 1 && /^(Under|Above) /.test(asked[0])) instead = `Showing cars ${asked[0].charAt(0).toLowerCase()}${asked[0].slice(1)} instead.`;
        else if (asked.length) instead = `Showing cars matching ${asked.join(", ")} instead.`;
        return `<div class="notice" role="status">${ICONS.alert}<div>
        <strong>We don't cover ${escapeHtml(brands)}.</strong>
        <p>${escapeHtml(instead)}</p>
    </div></div>`;
    }
    const covered = data.covered_makes || [];
    const coveredText = covered.length
        ? ` Showing the closest matches from the ${covered.length} brands we cover: ${covered.join(", ")}.`
        : "";
    return `<div class="notice" role="status">${ICONS.alert}<div>
        <strong>We don't cover ${escapeHtml(brands)} yet.</strong>
        <p>${escapeHtml(coveredText.trim())}</p>
    </div></div>`;
}

function buildRelaxationHints(hints) {
    if (!hints || !hints.length) return "";
    return `<ul class="hints">` + hints.map(h => {
        const n = h.would_return;
        const examples = h.top_models && h.top_models.length ? `, e.g. ${h.top_models.join(", ")}` : "";
        const detail = `${n} option${n === 1 ? "" : "s"}${escapeHtml(examples)}`;
        if (!h.key) return `<li class="hint-static">Without ${escapeHtml(h.drop)}: ${detail}</li>`;
        // clicking reruns the same query with this constraint dropped
        return `<li><button type="button" data-drop-key="${escapeHtml(h.key)}" class="hint-btn">
            <span><strong>Without ${escapeHtml(h.drop)}</strong><small>${detail}</small></span>${ICONS.arrow}
        </button></li>`;
    }).join("") + `</ul>`;
}

function buildDroppedBanner(data) {
    if (!data.dropped || !data.dropped.length) return "";
    return `<p class="dropped">Showing results without: ${escapeHtml(data.dropped.map(d => d.label).join(", "))}</p>`;
}

function buildDataStamp(data) {
    if (!data.data_as_of) return "";
    const [y, m, d] = String(data.data_as_of.exported).split("-").map(Number);
    const date = y && m && d
        ? new Date(y, m - 1, d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })
        : data.data_as_of.exported;
    // the pipeline run name is for debugging, not for shoppers: it sits in the tooltip only
    const run = data.data_as_of.kb_phase ? ` title="Data run: ${escapeHtml(data.data_as_of.kb_phase)}"` : "";
    return `<p class="data-stamp"${run}>Prices and specs updated ${escapeHtml(date)}</p>`;
}

// dropped-constraint banner + data stamp on the left; the sort control (v3 results with 2+ cars) and "Copy link" on the right
function buildResultsToolbar(data, link, sortable = false) {
    return `<div class="toolbar">
        <div class="toolbar-info">${buildDroppedBanner(data)}${buildDataStamp(data)}</div>
        <div class="toolbar-actions">${sortable ? buildSortControl() : ""}<button type="button" data-copy-link="${escapeHtml(link)}" class="btn btn-quiet">Copy link</button></div>
        ${sortable ? '<p class="sort-note" data-sort-note hidden></p>' : ""}
    </div>`;
}

// --- result card ---
// facts: electric -> "Range: 465 km"; CNG -> "Mileage: 26.4 km/kg" (never kmpl);
// others -> "Mileage: 19.2 kmpl". "Not verified" (the car page and compare use the same word) only when that value is truly null.
function buildFacts(car) {
    const eff = efficiency(car);
    const facts = [
        ["Gearbox", car.transmission_label || car.Transmission || "Not verified"],
        ["Fuel", car.Fuel_Type || "Not verified"],
        [eff.label, eff.text || "Not verified"]
    ];
    // "(single-speed EV)" repeats what "Electric" says; on a phone it is hidden so the facts line stays on one or two lines
    const value = v => {
        const m = /^(.*?)( \(single-speed EV\))$/.exec(v);
        return m ? `${escapeHtml(m[1])}<span class="fact-more">${escapeHtml(m[2])}</span>` : escapeHtml(v);
    };
    return `<ul class="facts">` + facts.map(([k, v]) => `<li><span class="fact-k">${k}:</span> <span class="fact-v">${value(v)}</span></li>`).join("") + `</ul>`;
}

// the external CarDekho link is a quiet text link under the price; "View details" is the primary action
function buildPriceLink(link) {
    if (!link) return "";
    return `<a class="price-link" href="${escapeHtml(link)}" target="_blank" rel="noopener noreferrer">On-road price on CarDekho ${ICONS.external}<span class="sr-only">(opens in a new tab)</span></a>`;
}

// v3 card: one quiet line under the price, "22 matching variants · On-road price on CarDekho". The first goes to the car page's variants
// section (linkCarTitles adds the search to it); either part is left out when the card has no data for it
function buildPriceLinks(car) {
    const n = Number(car.matching_variant_count) || 0;
    const vid = Number(car.variant_id) || 0;
    const href = `/car/${encodeURIComponent(slug(car.Make))}/${encodeURIComponent(slug(car.Model))}${vid ? `?variant_id=${vid}` : ""}#detail-variants`;
    const variants = n ? `<a class="variants-link" data-variants-link href="${escapeHtml(href)}">${n} matching variant${n === 1 ? "" : "s"}</a>` : "";
    const road = buildPriceLink(car.carDekhoLink);
    if (!variants && !road) return "";
    return `<p class="price-links">${variants}${variants && road ? '<span class="link-sep" aria-hidden="true">·</span>' : ""}${road}</p>`;
}

// rank 1 is "Top pick" only when nothing is unmet or unverified; otherwise it is the closest match we found
function rankBadge(car, index) {
    if (index !== 0) return "";
    const clean = !(car.violations || []).length && !(car.not_verified || []).length;
    return clean ? '<span class="rank">Top pick</span>' : '<span class="rank rank--close">Closest match</span>';
}

function buildCarCard(car, index, recs, topScore, intent) {
    const name = `${car.Make} ${car.Model}`;
    const image = car.carImage || "/static/pic.avif";
    const caption = car.imageAttribution
        ? `Image: ${car.imageAttribution}`
        : (/\.svg$/.test(image) ? "Illustration: no photo of this model yet" : "");
    const match = matchLevel(car.ranking_score, topScore);
    const chips = chipList(car);
    const reasons = buyerReasons(car, recs, intent, chips.map(c => c.text));
    const tags = buildExtraChips(chips);
    const link = car.carDekhoLink;
    return `
        <article class="car${index === 0 ? " car--top" : ""}" aria-label="${escapeHtml(name)}" data-make-slug="${escapeHtml(slug(car.Make))}" data-model-slug="${escapeHtml(slug(car.Model))}">
            <figure class="car-photo">
                ${rankBadge(car, index)}
                <img src="${escapeHtml(image)}" alt="${escapeHtml(name)}" loading="${index < 3 ? "eager" : "lazy"}" decoding="async">
                ${caption ? `<figcaption>${escapeHtml(caption)}</figcaption>` : ""}
            </figure>
            <div class="car-body">
                <div class="car-head">
                    <div>
                        <h3 class="car-title"><a href="${escapeHtml(`/car/${encodeURIComponent(slug(car.Make))}/${encodeURIComponent(slug(car.Model))}`)}">${escapeHtml(name)}</a></h3>
                        ${car.Variant ? `<p class="car-variant">${escapeHtml(car.Variant)}</p>` : ""}
                    </div>
                    <p class="car-price"><strong>${formatPrice(car["Ex-Showroom_Price"])}</strong><span>ex-showroom</span>${buildPriceLink(link)}</p>
                </div>
                ${buildFacts(car)}
                <div class="car-fit">
                    <span class="match match--${match.key}">${match.label}</span>
                    ${reasons.length ? `<ul class="reasons" aria-label="Why it stands out">${reasons.map(r => `<li>${ICONS.check}<span>${escapeHtml(r)}</span></li>`).join("")}</ul>` : ""}
                </div>
                <div class="car-foot">
                    ${tags ? `<ul class="tags" aria-label="Features and safety">${tags}</ul>` : ""}
                    <div class="car-actions">
                        <button type="button" class="btn btn-primary" data-detail aria-expanded="false">View details</button>
                    </div>
                </div>
            </div>
        </article>`;
}

// ============================================
// v3 engine results (data.engine === "v3")
// ============================================
// Everything below is only used when the response says engine "v3". With the old engine none of it runs and the
// cards above are built exactly as before. All review text (notes, quotes, labels) goes through escapeHtml; a link
// is only drawn for an http(s) URL.

const FEW_OWNERS_BELOW = 0.15;   // an owner line resting on under 15% of the sampled reviews is labelled "a few owners"
const MAX_V3_REASONS = 4;
const V3_REASONS_SHOWN = 2;      // the collapsed card shows this many "Why this car" lines; the rest sit behind their own "+N more reasons" button
const THEME_LABELS = {
    reliability: "Reliability", service_cost: "Service cost", service_experience: "Service experience",
    real_world_mileage: "Real-world mileage", build_issues: "Build issues", recurring_fault: "Reported fault",
    satisfaction: "Overall satisfaction", resale: "Resale value"
};
const MIN_LABELS = {
    min_airbags: v => `${v}+ airbags`, min_boot_space_litres: v => `${v}+ L boot`,
    min_ground_clearance_mm: v => `ground clearance ${v}+ mm`, min_ev_range_km: v => `${v}+ km range`,
    min_mileage_kmpl: v => `${v}+ kmpl`, min_mileage_km_per_kg: v => `${v}+ km/kg`,
    min_safety_stars: v => `${v}+ star safety`
};
// upper bounds shown in "What we understood"; length is asked in metres ("sub 4 metre"), so it is echoed in metres
const MAX_LABELS = {
    max_length_mm: v => `Under ${Number((v / 1000).toFixed(2))} m long`,
    max_boot_space_litres: v => `boot up to ${Number(v)} L`, max_ground_clearance_mm: v => `ground clearance up to ${Number(v)} mm`,
    max_ev_range_km: v => `up to ${Number(v)} km range`, max_mileage_kmpl: v => `up to ${Number(v)} kmpl`,
    max_mileage_km_per_kg: v => `up to ${Number(v)} km/kg`
};
function safeUrl(url) {
    try {
        const u = new URL(String(url));
        return u.protocol === "https:" || u.protocol === "http:" ? u.href : "";
    } catch (error) {
        return "";
    }
}

function monthYear(text) {
    const m = /^(\d{4})-(\d{2})/.exec(String(text || ""));
    if (!m) return "";
    const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return m[2] >= "01" && m[2] <= "12" ? `${names[Number(m[2]) - 1]} ${m[1]}` : "";
}

function sentenceCase(text) {
    const t = String(text || "").trim().toLowerCase();
    return t.charAt(0).toUpperCase() + t.slice(1);
}

function upperFirst(text) {
    const t = String(text || "");
    return t.charAt(0).toUpperCase() + t.slice(1);
}

// meta line pieces: each piece keeps its trailing separator, so a wrapped line never starts with a dot
function metaLine(parts, tail = "") {
    const list = parts.filter(Boolean);
    return list.map((t, i) => `<span class="seg${String(t).length <= 28 ? " seg--keep" : ""}">${escapeHtml(t)}${i < list.length - 1 || tail ? " \u00b7" : ""}</span>`).join(" ") + tail;
}

function externalLink(url, text) {
    const href = safeUrl(url);
    if (!href) return "";
    return `<a class="v3-link" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(text)} ${ICONS.external}<span class="sr-only">(opens in a new tab)</span></a>`;
}

// --- query echo: what the engine understood ---
// Returns chips { text, kind: "ask" | "soft" | "assumed" | "corrected", dropKey? } and the number of hard requirements.
function understoodChips(data) {
    const it = data.intent || {};
    const chips = [];
    let hard = 0;
    const need = (text) => { hard += 1; chips.push({ text, kind: "ask" }); };
    const b = it.budget || {};
    if (b.min != null && b.max != null) need(`${formatBudget(b.min)} to ${formatBudget(b.max)}`);
    else if (b.max != null) need(`Under ${formatBudget(b.max)}`);
    else if (b.min != null) need(`Above ${formatBudget(b.min)}`);
    (it.body_types || []).forEach(x => need(x.toUpperCase() === "SUV" || x === "mpv" ? x.toUpperCase() : upperFirst(x)));
    (it.fuel_types || []).forEach(x => need(x === "cng" ? "CNG" : upperFirst(x)));
    const t = it.transmission || {};
    if (t.family) need(upperFirst(t.family));
    // gearbox types asked for or ruled out ("DCT", "no CVT"); e-CVT rides along with a CVT exclusion, so it isn't repeated
    const GEARBOX = { manual: "Manual", imt: "iMT", amt: "AMT", dct: "DCT", cvt: "CVT", e_cvt: "e-CVT", torque_converter: "Torque converter", single_speed_ev: "Single-speed EV" };
    (t.include_types || []).forEach(x => need(GEARBOX[x] || x));
    (t.exclude_types || []).filter(x => !(x === "e_cvt" && (t.exclude_types || []).includes("cvt"))).forEach(x => need(`No ${GEARBOX[x] || x}`));
    if (it.seats_min != null) need(`${it.seats_min}+ seats`);
    (it.makes || []).forEach(x => need(x));
    (it.models || []).forEach(x => need(x));
    (it.required_features || []).forEach(x => need(FEATURE_LABELS[x] || x.replace(/_/g, " ")));
    Object.keys(MIN_LABELS).forEach(k => { if (it[k] != null) need(MIN_LABELS[k](it[k])); });
    Object.keys(MAX_LABELS).forEach(k => { if (it[k] != null) need(MAX_LABELS[k](it[k])); });
    (it.exclude_makes || []).forEach(x => need(`No ${x}`));
    (it.exclude_features || []).forEach(x => need(`No ${String(FEATURE_LABELS[x] || x.replace(/_/g, " ")).toLowerCase()}`));
    (it.exclude_body_types || []).forEach(x => need(`not ${x}`));
    (it.exclude_fuel_types || []).forEach(x => need(`not ${x}`));
    // a preference is not a requirement: the words say so ("Prefers: safety"), and the lighter fill is only a second cue
    if (it.use_case) chips.push({ text: `Prefers: ${String(it.use_case).replace(/_/g, " ")} use`, kind: "soft" });
    (it.soft_preferences || []).forEach(x => chips.push({ text: `Prefers: ${String(x).replace(/_/g, " ")}`, kind: "soft" }));
    const options = data.assumed_options || [];
    Object.entries(data.assumed || {}).forEach(([kind, values]) => {
        const opt = options.find(o => o.kind === kind);
        (values || []).forEach(v => chips.push({ text: kind === "fuel_types" && v === "cng" ? "CNG" : (v === "suv" || v === "mpv" ? v.toUpperCase() : upperFirst(v)), kind: "assumed", dropKey: opt ? opt.key : "" }));
    });
    (data.corrections || []).forEach(c => chips.push({ text: `${c.from} → ${c.to}`, kind: "corrected" }));
    // attributes the catalogue cannot filter on: shown so the shopper knows they changed nothing
    (data.ignored_terms || []).forEach(x => chips.push({ text: `Didn't use: ${x}`, kind: "ignored" }));
    return { chips, hard };
}

function buildQueryEcho(data) {
    const { chips } = understoodChips(data);
    if (!chips.length) return "";
    const tag = { assumed: "assumed", corrected: "corrected" };
    const items = chips.map(c => {
        const mark = tag[c.kind] ? `<span class="echo-mark">${tag[c.kind]}</span>` : "";
        const off = c.dropKey ? `<button type="button" class="echo-off" data-drop-key="${escapeHtml(c.dropKey)}" aria-label="Remove assumption: ${escapeHtml(c.text)}">Remove</button>` : "";
        const tip = c.kind === "ignored" ? ` title="We can't filter on this yet, so it didn't change the results."` : "";
        return `<li class="echo echo--${c.kind}"${tip}><span>${escapeHtml(c.text)}</span>${mark}${off}</li>`;
    }).join("");
    return `<section class="echo-box" aria-label="What we understood from your search">
        <h3 class="echo-title">What we understood</h3>
        <ul class="echo-list">${items}</ul>
    </section>`;
}

// a vague search ("good car") is not personalised: instead of a paragraph, four ways to narrow it down. Each phrase is added to the
// search and run again; every one is read by the parser (budget, seats and use, gearbox and use, mileage).
const REFINERS = [
    { label: "Under ₹10 lakh", add: "under 10 lakh" },
    { label: "Family / 7 seats", add: "family 7 seater" },
    { label: "City / automatic", add: "city automatic" },
    { label: "Best mileage", add: "best mileage" }
];

// nothing found: the parser read no requirement and no preference in the words, so the panel says so before anything else
const VAGUE_NOTHING_FOUND = "We didn't find a budget, body type or feature in that.";
function buildVagueNotice(nothingFound = false) {
    return `<div class="notice notice--vague" role="status">${ICONS.info.replace("<svg ", '<svg style="color:var(--accent-text)" ')}<div>
        <strong>${nothingFound ? VAGUE_NOTHING_FOUND : "This is a general shortlist, not personalised"}</strong>
        ${nothingFound ? "<p>This is a general shortlist, not personalised.</p>" : ""}
        <p>Tap one to narrow it down:</p>
        <div class="refiners">${REFINERS.map(r => `<button type="button" class="refiner" data-refine="${escapeHtml(r.add)}">${escapeHtml(r.label)}</button>`).join("")}</div>
    </div></div>`;
}

function buildRelaxedNotice(data) {
    if (data.personalised === false && data.recommendations && data.recommendations.length) {
        const found = understoodChips(data).chips.some(c => c.kind === "ask" || c.kind === "soft");
        return buildVagueNotice(!found);
    }
    if (!data.relaxation && !(data.message && data.recommendations && data.recommendations.length)) return "";
    const icon = ICONS.info.replace("<svg ", '<svg style="color:var(--accent-text)" ');
    const rx = data.relaxation;
    if (!rx || !Array.isArray(rx.moves)) {
        // the uncovered-brand banner already says this; don't repeat it in a second notice
        if (!rx && !data.no_confirmed && (data.unsupported_terms || []).length && /isn't in our catalogue/.test(data.message || "")) return "";
        const text = rx ? rx.message : data.message;
        return `<div class="notice" role="status">${icon}<div>
        <strong>${rx ? "Nothing matched every requirement" : (data.no_confirmed ? "Requirements not confirmed" : "Please note")}</strong>
        <p>${escapeHtml(text)}</p>
    </div></div>`;
    }
    const head = rx.far ? "Nothing close exists in our catalogue; these are the nearest cars."
        : "No car matches everything you asked for.";
    const pills = rx.moves.map(m => `<li class="relax-pill">${escapeHtml(m.label)}</li>`).join("");
    const nv = /Not confirmed in our data for the cars shown: (.+?)\.\s*$/.exec(rx.message || "");
    const alts = (rx.alternatives || []).map(a => `<li><button type="button" class="relax-alt" data-drop-key="${escapeHtml(a.key)}">Drop ${escapeHtml(a.label)} <span aria-hidden="true">·</span> ${a.models} ${a.models === 1 ? "model" : "models"}</button></li>`).join("");
    return `<div class="notice notice--relaxed" role="status">${icon}<div>
        <strong>${escapeHtml(head)}</strong>
        ${pills ? `<div class="relax-line">We relaxed: <ul class="relax-pills">${pills}</ul></div>` : ""}
        ${nv ? `<p>Not confirmed for the cars shown: ${escapeHtml(nv[1])}.</p>` : ""}
        ${alts ? `<p class="relax-line">Or drop one requirement instead:</p><ul class="relax-alts">${alts}</ul>` : ""}
    </div></div>`;
}

// --- match wording from the data ---
// relax.py words a violation with raw catalogue values ("suv, not sedan", "diesel, not petrol/cng"); it is not edited from the
// UI, so the display words are made here. Every body_type, fuel_type and transmission_family value in the catalogue is covered.
const TERM_WORDS = {
    suv: "SUV", muv: "MUV", mpv: "MPV", sedan: "sedan", hatchback: "hatchback", van: "van", pickup: "pickup",
    petrol: "petrol", diesel: "diesel", cng: "CNG", electric: "electric", hybrid: "hybrid",
    manual: "manual", automatic: "automatic"
};
const BODY_TERMS = ["suv", "muv", "mpv", "sedan", "hatchback", "van", "pickup"];

function displayTerm(raw) {
    const key = String(raw).trim().toLowerCase();
    return Object.prototype.hasOwnProperty.call(TERM_WORDS, key) ? TERM_WORDS[key] : key.replace(/_/g, " ");
}

// "<a>, not <b1>/<b2>" -> "SUV, not a sedan" / "Diesel, not petrol or CNG". Make names (already proper case) and anything that
// does not match the pattern come back unchanged.
function humanViolation(text) {
    const m = /^([^,]+), not (.+)$/.exec(String(text));
    if (!m) return String(text);
    const known = t => Object.prototype.hasOwnProperty.call(TERM_WORDS, t.trim().toLowerCase()) || /^[a-z]+(_[a-z]+)+$/.test(t.trim());
    const first = m[1], rest = m[2].split("/");
    if (!known(first) || !rest.every(known)) return String(text);
    const words = rest.map(displayTerm);
    const single = rest.length === 1 && BODY_TERMS.includes(rest[0].trim().toLowerCase());
    // "a SUV" would be wrong: an acronym read letter by letter ("an SUV", "an MPV") takes "an"
    const article = single ? (/^(SUV|MUV|MPV|[aeiou])/.test(words[0]) ? "an " : "a ") : "";
    const lead = displayTerm(first);
    return `${lead.charAt(0).toUpperCase()}${lead.slice(1)}, not ${article}${words.join(" or ")}`;
}

function v3MatchLabel(car, hard, personalised) {
    if (personalised === false) return { key: "neutral", text: car.match_label || "General pick, not personalised", detail: "" };
    // a blank value is not a pass: any unmet or unverified requirement is named on the card and the card never says "meets all"
    const violations = car.violations || [];
    const notVerified = car.not_verified || [];
    const detail = [
        ...violations.map(v => `Not met: ${humanViolation(v.text)}`),
        ...notVerified.map(t => `Not verified: ${t.replace(/ not verified$/, "")}`),
    ];
    if (violations.length) {
        const met = Math.max(hard - violations.length - notVerified.length, 0);
        return { key: "near", text: hard ? `Meets ${met} of ${hard} requirements` : "Near match", detail };
    }
    if (notVerified.length) {
        return { key: "near", text: hard ? `Confirmed on ${Math.max(hard - notVerified.length, 0)} of ${hard} requirements` : "Requirements not confirmed", detail };
    }
    if (!hard) return { key: "ok", text: "Ranked on your preferences", detail: "" };
    return { key: "ok", text: hard === 1 ? "Meets your requirement" : "Meets all your requirements", detail: "" };
}

// --- ratings line ---
// One line of real values, no bars: the raw rating and its source, then the standing as words ("above average among SUVs").
// The standing words come from the server's own caption (car.expert_standing / car.owner_standing) and are shown only when the
// server made a standing claim (band top/upper/lower/bottom); a small segment or too few ratings shows the rating alone.
// A part is left out when its data is missing, and the whole line when both are.
const STANDING_BANDS = ["top", "upper", "lower", "bottom"];

// the standing as words: the server's wording for the reviewers ("above average for SUVs"); for owners the average bands alone, since the
// segment was just named on the reviewers' side of the same line
function standingWords(st, withSegment) {
    if (!STANDING_BANDS.includes(st.band)) return "";
    const tail = String(st.caption || "").split(" · ").pop();
    if (!/^(among|above|below) /.test(tail)) return "";
    if (withSegment) return tail.replace(/^(above|below) average among /, "$1 average for ");
    return tail.replace(/^((?:above|below) average)\b.*$/, "$1");
}

// the parts of the ratings line, one per source that has data: label, score, scale, the "from N ratings" lead, the bracket words
function ratingEntries(car) {
    const ex = car.expert_standing, ow = car.owner_standing, out = [];
    if (ex && typeof ex === "object" && ex.score != null && ex.scale_max != null)
        out.push({ label: "Reviewers", score: ex.score, scale: ex.scale_max, lead: "", count: "", low: false, bracket: [ex.source, standingWords(ex, true)] });
    if (ow && typeof ow === "object" && ow.rating != null && ow.scale_max != null) {
        const n = ow.rating_count != null && !isNaN(ow.rating_count) ? Number(ow.rating_count).toLocaleString("en-IN") : "";
        const low = ow.band === "low_confidence";
        out.push({ label: "Owners", score: ow.rating, scale: ow.scale_max, count: n, low,
            lead: n ? `from ${low ? "only " : ""}${n} rating${Number(ow.rating_count) === 1 ? "" : "s"}` : "", bracket: [standingWords(ow, false)] });
    }
    return out;
}

function ratingPart(label, value, scale, lead, bracket) {
    const inner = bracket.filter(Boolean).map(escapeHtml).join(", ");
    return `<span class="rating-part">${label}: <strong>${trimNumber(Number(value), 1)}/${trimNumber(Number(scale), 0)}</strong>${lead ? " " + escapeHtml(lead) : ""}${inner ? ` (${inner})` : ""}</span>`;
}

// the full line (car page and reviews panel): source and standing in words
function buildRatingsLine(car) {
    const parts = ratingEntries(car).map(e => ratingPart(e.label, e.score, e.scale, e.lead, e.bracket));
    return parts.length ? `<p class="ratings">${parts.join('<span class="rating-sep" aria-hidden="true"> · </span>')}</p>` : "";
}

// the collapsed card's line: "Reviewers 8/10 · Owners 4.6/5 (1,068)". The source and the standing words ("above average for SUVs",
// shown only when the server made a standing claim) are in the title, and in the full line inside the reviews panel.
function buildRatingsOneLine(car) {
    const entries = ratingEntries(car);
    if (!entries.length) return "";
    const score = e => `${trimNumber(Number(e.score), 1)}/${trimNumber(Number(e.scale), 0)}`;
    const parts = entries.map(e => `<span class="rating-part">${e.label} <strong>${score(e)}</strong>${e.count ? ` (${e.low ? "only " : ""}${escapeHtml(e.count)})` : ""}</span>`);
    const tip = entries.map(e => {
        const inner = e.bracket.filter(Boolean).join(", ");
        return `${e.label}: ${score(e)}${e.lead ? " " + e.lead : ""}${inner ? ` (${inner})` : ""}`;
    }).join(" · ");
    return `<p class="ratings" title="${escapeHtml(tip)}">${parts.join('<span class="rating-sep" aria-hidden="true"> · </span>')}</p>`;
}

function hasStandingWords(car) {
    return ratingEntries(car).some(e => e.bracket.some((b, i) => b && (e.label === "Owners" || i > 0)));
}

// --- reviews ---
// The collapsed card shows the one-line ratings summary, at most 2 "why" bullets and one caveat pill. "What reviewers say",
// "What owners say" and the full Caveats sit in one panel (`data-more` + `hidden`) that the card's "Reviews and owner feedback (n)"
// button opens; n counts the items in it.
let reviewsSeq = 0;

function buildExpertBlock(car) {
    const notes = (car.expert_notes || []).slice(0, 2);
    const hasScore = car.scores && car.scores.expert != null;
    let body;
    if (notes.length) {
        body = notes.map(n => {
            const meta = metaLine([n.source, sentenceCase(n.source_aspect),
                `${trimNumber(Number(n.score), 1)}/${trimNumber(Number(n.scale_max), 0)}`, monthYear(n.published_on)]);
            const q = n.quote && n.quote.text
                ? `<blockquote class="v3-quote"><p>“${escapeHtml(n.quote.text)}”</p>${externalLink(n.quote.source_url || n.source_url, "Read the review")}</blockquote>`
                : "";
            return `<li><p class="line-meta">${meta}</p><p class="line-note">${escapeHtml(n.note)}</p>${q}</li>`;
        }).join("");
        body = `<ul class="lines">${body}</ul>`;
    } else if (hasScore) {
        body = `<p class="muted">No review notes to show for this search.</p>`;
    } else {
        body = `<p class="muted">No expert review on file for this model.</p>`;
    }
    return `<section class="evi" aria-label="What reviewers say"><h4>What reviewers say</h4>${body}</section>`;
}

function ownerMeta(n) {
    const name = n.theme === "recurring_fault"
        ? `Reported fault${n.label ? ": " + n.label : ""}`
        : `${THEME_LABELS[n.theme] || upperFirst(String(n.theme || "").replace(/_/g, " "))}${n.label ? " - " + n.label : ""}`;
    const dir = n.theme === "recurring_fault" ? "" : upperFirst(n.direction || "");
    const count = `${Number(n.mentions)} of ${Number(n.posts_sampled)} reviews, ${n.source}`;
    const few = Number(n.share) < FEW_OWNERS_BELOW || (n.share == null && Number(n.mentions) / Number(n.posts_sampled) < FEW_OWNERS_BELOW);
    return { parts: [name, dir, count], few, dir: n.direction };
}

function ownerMetaHtml(n) {
    const m = ownerMeta(n);
    return metaLine(m.parts, m.few ? ' <span class="few">a few owners</span>' : "");
}

// owner lines shown under "What owners say": a theme already listed under Caveats is not repeated here
function ownerNotesShown(car) {
    const key = n => `${n.theme}|${n.label || ""}`;
    const seen = new Set((car.caveats || []).map(key));
    return (car.owner_notes || []).filter(n => !seen.has(key(n))).slice(0, 2);
}

function buildOwnerBlock(car) {
    const notes = ownerNotesShown(car);
    const st = car.owner_standing;
    let body;
    if (notes.length) {
        body = `<ul class="lines">` + notes.map(n => {
            return `<li><p class="line-meta">${ownerMetaHtml(n)}</p>${n.note ? `<p class="line-note">${escapeHtml(n.note)}</p>` : ""}</li>`;
        }).join("") + `</ul>`;
    } else if (st && st.summary) {
        // no theme line has enough verified mentions: the ratings summary instead of an empty block
        body = `<p class="line-note owner-summary">${escapeHtml(st.summary)}</p>`;
    } else if (car.scores && car.scores.owner != null) {
        body = `<p class="muted">No owner review themes to show for this search.</p>`;
    } else {
        body = `<p class="muted">No owner ratings available for this model.</p>`;
    }
    return `<section class="evi" aria-label="What owners say"><h4>What owners say</h4>${body}</section>`;
}

// fact ids the grounded explanation cites, in order of first use (they become the numbered sources)
function ragOrder(rag) {
    const facts = rag.facts || {}, order = [];
    (rag.sentences || []).forEach(s => (s.cites || []).filter(id => facts[id]).forEach(id => { if (!order.includes(id)) order.push(id); }));
    return order;
}

// items behind the "Reviews" toggle; the button is drawn only when this is above 0
function behindCount(car) {
    const reasons = (car.reasons || []).slice(0, MAX_V3_REASONS).length;
    let n = (car.expert_notes || []).slice(0, 2).length + (car.caveats || []).length;
    const ow = ownerNotesShown(car).length;
    n += ow || (car.owner_standing && car.owner_standing.summary ? 1 : 0);
    if (car.explanation_rag) n += ragOrder(car.explanation_rag).length + reasons;  // reasons past the shown 2 have their own button, not this toggle
    return n;
}

// the budget-fit reason is the spec reason for the value_for_budget criterion: fields ["price_ex_showroom"] alone (the price
// criterion also lists body_type). Only looked for when the search has a budget.
function isBudgetReason(r) {
    const f = r && r.fields;
    return Array.isArray(f) && f.length === 1 && f[0] === "price_ex_showroom" && r.evidence_class === "spec";
}

// the reasons in display order: a budget search always shows its budget-fit reason among the first V3_REASONS_SHOWN
function orderReasons(reasons, intent) {
    const budget = intent && intent.budget && intent.budget.max;
    const at = budget ? reasons.findIndex(isBudgetReason) : -1;
    if (at < V3_REASONS_SHOWN) return reasons;
    const out = reasons.slice();
    out.splice(V3_REASONS_SHOWN - 1, 0, out.splice(at, 1)[0]);
    return out;
}

// the reasons list; those past the shown 2 start hidden behind an inline "+N more reasons" button
function buildReasonsList(reasons, id) {
    const extra = reasons.length - V3_REASONS_SHOWN;
    const items = reasons.map((r, i) => `<li${i >= V3_REASONS_SHOWN ? " data-more-reason hidden" : ""}>${ICONS.check}<span>${escapeHtml(r.text)}</span></li>`).join("");
    const button = extra > 0
        ? `<button type="button" class="reasons-toggle" data-reasons-toggle data-more-count="${extra}" aria-expanded="false" aria-controls="${id}">+${extra} more reason${extra === 1 ? "" : "s"}</button>` : "";
    return `<ul class="reasons reasons--v3" id="${id}">${items}</ul>${button}`;
}

function toggleReasons(button) {
    const open = button.getAttribute("aria-expanded") !== "true";
    const list = document.getElementById(button.getAttribute("aria-controls"));
    button.setAttribute("aria-expanded", String(open));
    const n = Number(button.dataset.moreCount);
    button.textContent = open ? "Fewer reasons" : `+${n} more reason${n === 1 ? "" : "s"}`;
    if (list) list.querySelectorAll("[data-more-reason]").forEach(el => { el.hidden = !open; });
}

// grounded explanation: the sentences with numbered source markers, then the numbered sources (hidden until the card is expanded)
function buildWhyRag(car, reasons, reviewsId) {
    const rag = car.explanation_rag;
    const facts = rag.facts || {};
    const order = ragOrder(rag);           // fact ids in order of first use
    const numberOf = id => order.indexOf(id) + 1;
    const sentences = (rag.sentences || []).map(s => {
        const markers = (s.cites || []).filter(id => facts[id]).map(id => {
            const n = numberOf(id);
            return `<a class="cite" href="#src-${reviewsId}-${n}" data-cite aria-label="${escapeHtml(`Source ${n}: ${facts[id].label || ""}`)}">${n}</a>`;
        }).join("");
        return `${escapeHtml(s.text)}${markers}`;
    }).join(" ");
    const sources = order.map((id, i) => {
        const f = facts[id], n = i + 1;
        const url = String(f.source_url || "");
        const name = f.source ? (/^https?:\/\//i.test(url)
            ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(f.source)}<span class="sr-only"> (opens in a new tab)</span></a>`
            : escapeHtml(f.source)) : "";
        const date = monthYear(f.date);
        return `<li id="src-${reviewsId}-${n}" tabindex="-1">${escapeHtml(f.label || "")}${name ? ` · ${name}` : ""}${date ? ` · ${escapeHtml(date)}` : ""}</li>`;
    }).join("");
    const template = reasons.length
        ? `<p class="why-sub" data-more hidden>How the engine scored it</p><ul class="reasons reasons--v3">${reasons.map(r => `<li data-more hidden>${ICONS.check}<span>${escapeHtml(r.text)}</span></li>`).join("")}</ul>` : "";
    return `<section class="why" aria-label="Why this car"><h4>Why this car</h4>
        <p class="why-rag">${sentences}</p>
        <p class="why-rag-note">${ICONS.info}<span>Written by AI from the numbered sources, and checked against them before showing.</span></p>
        ${order.length ? `<ol class="why-sources" data-more hidden>${sources}</ol>` : ""}${template}</section>`;
}

// A citation opens the card to show its source. The clicked citation stays where it is on screen (the source list opens below
// it), focus moves to the source item without the browser's own scroll, and the source is scrolled only as far as needed.
function followCite(link) {
    const card = link.closest(".car--v3");
    const target = card && card.querySelector(`[id="${link.getAttribute("href").slice(1)}"]`);
    if (!card || !target) return;
    const before = link.getBoundingClientRect().top;
    if (card.dataset.reviews === "collapsed") {
        const button = card.querySelector("[data-reviews-toggle]");
        if (button) toggleReviews(button);
    }
    const drift = link.getBoundingClientRect().top - before;
    if (drift) window.scrollBy(0, drift);
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" });
    target.classList.add("is-target");
    setTimeout(() => target.classList.remove("is-target"), 1600);
}

function buildReviewsToggle(controlsId, n) {
    return `<button type="button" class="btn btn-quiet btn-reviews" data-reviews-toggle aria-expanded="false" aria-controls="${controlsId}"><span>Reviews (${n})</span>${ICONS.chevron}</button>`;
}

function toggleReviews(button) {
    const card = button.closest(".car--v3");
    if (!card) return;
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(open));
    card.dataset.reviews = open ? "expanded" : "collapsed";
    card.querySelectorAll("[data-more]").forEach(el => { el.hidden = !open; });
}

// full list, shown behind the toggle
function buildCaveats(car) {
    const items = car.caveats || [];
    if (!items.length) return "";
    return `<section class="caveats" aria-label="Caveats from owners">
        <h4>${ICONS.info}Caveats</h4>
        <ul class="lines">` + items.map(n => {
            return `<li><p class="line-meta">${ownerMetaHtml(n)}</p>${n.note ? `<p class="line-note">${escapeHtml(n.note)}</p>` : ""}</li>`;
        }).join("") + `</ul></section>`;
}

// collapsed card: the first caveat as one line (a list item: it wraps in the same row as the tags), the rest (and the notes) behind the toggle
function buildCaveatPill(car) {
    const items = car.caveats || [];
    if (!items.length) return "";
    const c = items[0];
    const what = c.label || THEME_LABELS[c.theme] || String(c.theme || "").replace(/_/g, " ");
    const text = `Owners report: ${what.charAt(0).toLowerCase()}${what.slice(1)}${items.length > 1 ? ` (+${items.length - 1} more)` : ""}`;
    return `<li class="caveat-pill" title="${escapeHtml(text)}">${ICONS.info}<span>${escapeHtml(text)}</span></li>`;
}

// unverified requirements are already named as pills under the match label on personalised cards; repeat them here
// only when no match label lists them (general, non-personalised picks)
// catalogue columns behind each feature key (the same ones the server's reasons list in `fields`)
const FEATURE_FIELDS = {
    sunroof: "sunroof", adas: "adas_available", camera_360: "camera_360", ventilated_seats: "ventilated_front_seats",
    cruise_control: "cruise_control", wireless_charging: "wireless_charging", heads_up_display: "heads_up_display",
    android_auto: "android_auto", apple_carplay: "apple_carplay"
};

// does a reason on the card already say this feature ("Has sunroof, as you asked")? Compared by the feature's column when the reason lists
// its fields, else by the label in the text.
function reasonCoversFeature(reasons, key) {
    const label = String(FEATURE_LABELS[key] || key).toLowerCase();
    return reasons.some(r => (Array.isArray(r.fields) && r.fields.includes(FEATURE_FIELDS[key]))
        || String(r.text || "").toLowerCase().includes(label));
}

// `shown`: the reasons the collapsed card actually shows; a feature tag that repeats one of them is dropped
function v3Chips(car, personalised, shown = []) {
    const chips = [];
    (car.matched_features || []).filter(f => !reasonCoversFeature(shown, f))
        .forEach(f => chips.push({ text: FEATURE_LABELS[f] || f, kind: "feature", icon: ICONS.check }));
    const notVerified = car.not_verified || [];
    if (car.safety) {
        const year = car.safety.year ? ` (${car.safety.year})` : "";
        chips.push({ text: `${car.safety.stars_adult}-star ${car.safety.testing_body}${year}`, kind: "safety", icon: ICONS.star });
    } else if (!notVerified.some(t => /crash rating/i.test(t))) {
        chips.push({ text: NO_RATING_LABEL, kind: "unverified", icon: ICONS.info });
    }
    if (personalised === false) notVerified.forEach(t => chips.push({ text: upperFirst(t), kind: "unverified", icon: ICONS.info }));
    return chips;
}

// `quietLabel`: every card in this search meets every requirement, which the turn says once, so the card drops its own label
function buildV3Card(car, index, hard, personalised, intent, quietLabel = false) {
    const name = `${car.Make} ${car.Model}`;
    const image = car.carImage || "/static/pic.avif";
    const caption = car.imageAttribution
        ? `Image: ${car.imageAttribution}`
        : (/\.svg$/.test(image) ? "Illustration: no photo of this model yet" : "");
    const label = v3MatchLabel(car, hard, personalised);
    const reasons = orderReasons((car.reasons || []).slice(0, MAX_V3_REASONS), intent);
    const link = car.carDekhoLink;
    const also = car.also_available_from;
    const alsoText = also && also["Ex-Showroom_Price"] ? `Also available from ${formatPrice(also["Ex-Showroom_Price"])}${also.variant ? ` (${also.variant})` : ""}` : "";
    // on phones the line is cut to one row (CSS); the whole text stays in the title
    const alsoHtml = alsoText
        ? `<p class="also" title="${escapeHtml(alsoText)}">Also available from <strong>${formatPrice(also["Ex-Showroom_Price"])}</strong>${also.variant ? ` (${escapeHtml(also.variant)})` : ""}</p>` : "";
    const detail = Array.isArray(label.detail) && label.detail.length
        ? `<ul class="unmet" aria-label="Requirements this car does not meet or could not confirm">${label.detail.map(d => `<li>${escapeHtml(d)}</li>`).join("")}</ul>` : "";
    const shownReasons = car.explanation_rag ? [] : reasons.slice(0, V3_REASONS_SHOWN);
    const chips = v3Chips(car, personalised, shownReasons);
    const caveat = buildCaveatPill(car);
    const behind = behindCount(car);
    const reviewsId = `reviews-${++reviewsSeq}`;
    const ragNote = !car.explanation_rag && car.rag_fallback ? ragFallbackNote(car.rag_fallback) : "";
    const why = car.explanation_rag ? buildWhyRag(car, reasons, reviewsId)
        : reasons.length ? `<section class="why" aria-label="Why this car"><h4>Why this car</h4>${buildReasonsList(reasons, `reasons-${reviewsId}`)}${ragNote}</section>` : ragNote;
    return `
        <article class="car car--v3${index === 0 ? " car--top" : ""}" data-rank-index="${index}"${behind ? ' data-reviews="collapsed"' : ""} aria-label="${escapeHtml(name)}" data-make-slug="${escapeHtml(slug(car.Make))}" data-model-slug="${escapeHtml(slug(car.Model))}"${car.variant_id != null ? ` data-variant-id="${escapeHtml(car.variant_id)}"` : ""}>
            <figure class="car-photo">
                ${rankBadge(car, index)}
                <img src="${escapeHtml(image)}" alt="${escapeHtml(name)}" loading="${index < 3 ? "eager" : "lazy"}" decoding="async">
                ${caption ? `<figcaption>${escapeHtml(caption)}</figcaption>` : ""}
            </figure>
            <div class="car-body">
                <div class="car-head">
                    <div>
                        <h3 class="car-title"><a href="${escapeHtml(`/car/${encodeURIComponent(slug(car.Make))}/${encodeURIComponent(slug(car.Model))}`)}">${escapeHtml(name)}</a></h3>
                        ${car.Variant ? `<p class="car-variant">${escapeHtml(car.Variant)}</p>` : ""}
                    </div>
                    <div class="car-price"><strong>${formatPrice(car["Ex-Showroom_Price"])}</strong><span>ex-showroom</span>${buildPriceLinks(car)}</div>
                </div>
                ${alsoHtml}
                ${buildFacts(car)}
                <div class="v3-fit">
                    ${quietLabel ? "" : `<p class="fit-label fit-label--${label.key}">${escapeHtml(label.text)}</p>`}
                    ${detail}
                    ${buildRatingsOneLine(car)}
                </div>
                ${why}
                <div class="car-foot">
                    ${caveat || chips.length ? `<ul class="tags" aria-label="Caveats, features, safety and what is not verified">${caveat}${buildExtraChips(chips)}</ul>` : ""}
                    <div class="car-actions">
                        <button type="button" class="btn btn-quiet btn-specs" data-detail aria-expanded="false">${DETAIL_LABEL}</button>
                        ${buildCompareButton(car)}
                        ${behind ? buildReviewsToggle(reviewsId, behind) : ""}
                    </div>
                </div>
            </div>
            ${behind ? `<div class="v3-more" id="${reviewsId}" data-more hidden>
                ${hasStandingWords(car) ? buildRatingsLine(car) : ""}
                <div class="evi-grid">${buildExpertBlock(car)}${buildOwnerBlock(car)}</div>
                ${buildCaveats(car)}
            </div>` : ""}
        </article>`;
}

function buildSourcesFooter(recs, data) {
    const dates = [];
    recs.forEach(c => (c.expert_notes || []).forEach(n => { if (/^\d{4}-\d{2}/.test(n.published_on || "")) dates.push(String(n.published_on).slice(0, 7)); }));
    dates.sort();
    const span = dates.length ? (monthYear(dates[0]) === monthYear(dates[dates.length - 1]) ? monthYear(dates[0]) : `${monthYear(dates[0])} to ${monthYear(dates[dates.length - 1])}`) : "";
    const exported = data.data_as_of && data.data_as_of.exported ? escapeHtml(data.data_as_of.exported) : "";
    return `<p class="sources">Expert scores and notes are from Autocar India${span ? ` (reviews dated ${escapeHtml(span)}, each note shows its own date)` : ""}; owner ratings and themes are from CarWale user reviews${exported ? ` (data exported ${exported})` : ""}. Notes are short summaries, not the original text: use the links to read the originals.</p>`;
}

// ============================================
// Compare (up to 4 cars) and sort
// ============================================
// Selection is page-level and lives in sessionStorage so it survives new searches and the trip to /compare and back.
// Every storage call is in try/catch; without storage the selection still works for the life of the page.
const COMPARE_KEY = "carrec.compare";
const COMPARE_MAX = 4;
let compareMemory = [];

function compareName(item) {
    return `${item.model || item.name} ${item.variant || ""}`.trim();
}

function compareState() {
    try {
        const list = JSON.parse(sessionStorage.getItem(COMPARE_KEY) || "[]");
        if (Array.isArray(list)) {
            compareMemory = list.filter(x => x && Number(x.variant_id) > 0).slice(0, COMPARE_MAX);
        }
    } catch (error) { /* storage blocked or unreadable: keep the in-page copy */ }
    return compareMemory.slice();
}

function saveCompareState(list) {
    compareMemory = list.slice(0, COMPARE_MAX);
    try { sessionStorage.setItem(COMPARE_KEY, JSON.stringify(compareMemory)); } catch (error) { /* in-page copy only */ }
}

// Pure: the list after pressing Compare on `item`. action is "added", "removed" or "full" (a fifth car changes nothing).
function toggleCompare(list, item) {
    const id = Number(item.variant_id);
    if (list.some(x => Number(x.variant_id) === id)) return { list: list.filter(x => Number(x.variant_id) !== id), action: "removed" };
    if (list.length >= COMPARE_MAX) return { list: list.slice(), action: "full" };
    return { list: [...list, { variant_id: id, name: item.name, model: item.model, variant: item.variant }], action: "added" };
}

// /compare?ids=1,2,3&q=...&drop=...&sort=...  (the commas in ids stay readable; sort is left out for best match)
function compareUrl(list, q, drop, sort) {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    const d = Array.isArray(drop) ? drop.join(",") : (drop || "");
    if (d) params.set("drop", d);
    if (sort && sort !== "best") params.set("sort", sort);
    const rest = params.toString();
    return `/compare?ids=${list.map(x => Number(x.variant_id)).join(",")}${rest ? "&" + rest : ""}`;
}

function buildCompareButton(car) {
    if (car.variant_id == null) return "";
    const name = `${car.Make} ${car.Model}`;
    return `<button type="button" class="btn btn-quiet btn-compare" data-compare="${escapeHtml(car.variant_id)}" data-compare-name="${escapeHtml(name)}" data-compare-model="${escapeHtml(car.Model)}" data-compare-variant="${escapeHtml(car.Variant || "")}" aria-label="${escapeHtml(`Compare ${name} ${car.Variant || ""}`.trim())}" aria-pressed="false"><span class="compare-text">Compare</span></button>`;
}

// Pure: should the tray be a small pill? Yes when none of the selected cars is in the latest results, unless the person opened it
// (pref "open") or closed it (pref "closed") by hand since the last search or change.
function trayCollapsed(list, resultIds, pref) {
    if (pref === "open") return false;
    if (pref === "closed") return true;
    const here = resultIds.map(String);
    return !list.some(x => here.includes(String(x.variant_id)));
}

// the inner markup of the tray; "" when nothing is selected. Wide screens list the cars as pills; narrow ones show a count.
// collapsed: just the "Compare (2)" pill, which opens the tray; the open tray has a button that folds it back.
function buildCompareTray(list, q, drop, sort, collapsed = false) {
    const n = list.length;
    if (!n) return "";
    if (collapsed) {
        return `<button type="button" class="compare-fab" data-compare-expand aria-expanded="false" aria-controls="compare-tray" aria-label="Compare, ${n} car${n === 1 ? "" : "s"} selected. Open the compare bar.">Compare (${n})</button>`;
    }
    const pills = list.map(x => `<li class="compare-pill"><span>${escapeHtml(compareName(x))}</span><button type="button" data-compare-remove="${escapeHtml(x.variant_id)}" aria-label="Remove ${escapeHtml(`${x.name} ${x.variant || ""}`.trim())}">${ICONS.close}</button></li>`).join("");
    const go = n < 2
        ? '<span class="btn btn-primary" aria-disabled="true">Compare</span>'
        : `<a class="btn btn-primary" href="${escapeHtml(compareUrl(list, q, drop, sort))}">Compare<span class="compare-more"> ${n} cars</span></a>`;
    return `<div class="wrap">
        <ul class="compare-pills" aria-label="Cars to compare">${pills}</ul>
        ${n < 2 ? '<p class="compare-hint">Pick 1 more car to compare</p>' : `<p class="compare-count">${n} cars selected</p>`}
        <button type="button" class="btn btn-quiet" data-compare-clear aria-label="Clear the comparison">Clear</button>
        ${go}
        <button type="button" class="compare-fold" data-compare-collapse aria-expanded="true" aria-controls="compare-tray" aria-label="Hide the compare bar">${ICONS.chevron}</button>
    </div>`;
}

// the search the tray's link should open the comparison from: the latest turn, else the URL
function compareContext() {
    const turns = document.querySelectorAll("[data-turn]");
    const last = turns[turns.length - 1];
    if (!last) { const u = searchFromUrl(); return { q: u.q, drop: u.drop, sort: u.sort }; }
    const cards = last.querySelector(".cards");
    return { q: last.dataset.q || "", drop: last.dataset.drop || "", sort: cards ? cards.dataset.sort : "" };
}

let searchSeq = 0;
let trayPref = "";   // "open" / "closed" after a tap on the pill / the fold button; reset by a new search or a change to the selection

// variant ids of the cards in the latest turn
function latestResultIds() {
    const turns = document.querySelectorAll("[data-turn]");
    const last = turns[turns.length - 1];
    return last ? [...last.querySelectorAll("[data-compare]")].map(b => b.dataset.compare) : [];
}

// the page's bottom padding follows what the tray really covers (pill or bar), so the last card's buttons are never hidden
function syncTrayPadding(tray) {
    // offsetHeight, not the bounding box: the tray slides in with a transform. The pill also floats above the bottom edge.
    const covered = tray && !tray.hidden ? Math.ceil(tray.offsetHeight + (parseFloat(getComputedStyle(tray).bottom) || 0)) : 0;
    document.documentElement.style.setProperty("--tray-h", `${Math.max(covered, 0)}px`);
}

function renderCompareTray() {
    if (typeof document === "undefined") return;
    const page = document.querySelector(".results-page, .car-page");
    if (!page) return;
    const onCarPage = page.classList.contains("car-page");
    let tray = document.getElementById("compare-tray");
    if (!tray) {
        tray = document.createElement("div");
        tray.id = "compare-tray";
        tray.className = "compare-tray";
        tray.setAttribute("role", "region");
        tray.setAttribute("aria-label", "Compare cars");
        tray.hidden = true;
        tray.addEventListener("click", e => {
            const remove = e.target.closest("[data-compare-remove]");
            if (remove) changeCompare(list => {
                const item = list.find(x => String(x.variant_id) === remove.dataset.compareRemove);
                return item ? toggleCompare(list, item) : { list, action: "none", item };
            });
            if (e.target.closest("[data-compare-clear]")) {
                trayPref = "";
                saveCompareState([]);
                refreshCompare();
                setSearchStatus("Comparison cleared.");
            }
            const expand = e.target.closest("[data-compare-expand]");
            if (expand || e.target.closest("[data-compare-collapse]")) {
                trayPref = expand ? "open" : "closed";
                renderCompareTray();
                const next = tray.querySelector(expand ? "[data-compare-collapse]" : "[data-compare-expand]");
                if (next) next.focus();
                setSearchStatus(expand ? "Compare bar opened." : "Compare bar hidden.");
            }
        });
        page.appendChild(tray);
    }
    const list = compareState();
    const ctx = compareContext();
    // on the car page there are no result cards, so the bar stays open unless it was folded by hand
    const collapsed = trayCollapsed(list, onCarPage ? list.map(x => x.variant_id) : latestResultIds(), trayPref);
    tray.innerHTML = buildCompareTray(list, ctx.q, ctx.drop, ctx.sort, collapsed);
    tray.hidden = list.length === 0;
    tray.classList.toggle("compare-tray--collapsed", collapsed);
    document.body.classList.toggle("has-compare-tray", list.length > 0);
    syncTrayPadding(tray);
}

// every Compare button mirrors the selection; with 4 selected the others stay focusable but are marked aria-disabled
function syncCompareButtons(root) {
    const list = compareState();
    const full = list.length >= COMPARE_MAX;
    (root || document).querySelectorAll("[data-compare]").forEach(btn => {
        const on = list.some(x => String(x.variant_id) === btn.dataset.compare);
        btn.setAttribute("aria-pressed", on ? "true" : "false");
        btn.classList.toggle("is-added", on);
        const text = btn.querySelector(".compare-text");
        if (text) text.textContent = on ? "Added" : (btn.dataset.compareLabel || "Compare");
        const icon = btn.querySelector("svg");
        if (on && !icon) btn.insertAdjacentHTML("afterbegin", ICONS.check);
        if (!on && icon) icon.remove();
        if (full && !on) { btn.setAttribute("aria-disabled", "true"); btn.title = "You can compare up to 4 cars"; }
        else { btn.removeAttribute("aria-disabled"); btn.removeAttribute("title"); }
    });
}

function refreshCompare() {
    renderCompareTray();
    syncCompareButtons(document);
}

// `change(list)` returns { list, action, item? }; saves, redraws and says what happened in the status line
function changeCompare(change) {
    const before = compareState();
    const result = change(before);
    if (result.action === "full") {
        setSearchStatus("You can compare up to 4 cars. Remove one first.");
        return;
    }
    if (result.action === "none") return;
    trayPref = "";
    saveCompareState(result.list);
    refreshCompare();
    const item = before.concat(result.list).find(x => !(result.action === "added" ? before : result.list).some(y => y.variant_id === x.variant_id));
    const name = item ? compareName(item) : "Car";
    setSearchStatus(result.action === "added"
        ? `${name} added to compare. ${result.list.length} of ${COMPARE_MAX} selected.`
        : `${name} removed from compare. ${result.list.length} of ${COMPARE_MAX} selected.`);
}

function onCompareButton(btn) {
    if (btn.getAttribute("aria-disabled") === "true") {
        setSearchStatus("You can compare up to 4 cars. Remove one first.");
        return;
    }
    changeCompare(list => toggleCompare(list, {
        variant_id: Number(btn.dataset.compare), name: btn.dataset.compareName,
        model: btn.dataset.compareModel, variant: btn.dataset.compareVariant
    }));
}

// --- sort ---
const SORT_OPTIONS = [
    { key: "best", label: "Best match", said: "best match" },
    { key: "price", label: "Price", said: "price, lowest first" },
    { key: "mileage", label: "Mileage", said: "mileage, highest first" },
    { key: "safety", label: "Safety", said: "safety rating, most adult stars first" }
];
const SORT_KEYS = SORT_OPTIONS.map(o => o.key);
const MILEAGE_GROUPS = ["kmpl", "kmkg", "range"];
let sortSeq = 0;
const sortableRecs = new WeakMap();   // the turn's cards in best-match order, keyed by the turn's result box

// New order as an array of indices into recs. Stable: ties keep best-match order. Unknown values go last.
function sortCars(recs, key) {
    const idx = recs.map((_, i) => i);
    const cmpNullLast = (a, b, dir) => (a == null) - (b == null) || (a == null ? 0 : dir * (a - b));
    let cmp;
    if (key === "price") {
        cmp = (a, b) => cmpNullLast(Number(recs[a]["Ex-Showroom_Price"]) || null, Number(recs[b]["Ex-Showroom_Price"]) || null, 1);
    } else if (key === "mileage") {
        // one unit per group, so a litre of petrol is never ranked against a kilogram of CNG or a battery
        cmp = (a, b) => {
            const ea = efficiency(recs[a]), eb = efficiency(recs[b]);
            return (MILEAGE_GROUPS.indexOf(ea.kind) - MILEAGE_GROUPS.indexOf(eb.kind)) || cmpNullLast(ea.value, eb.value, -1);
        };
    } else if (key === "safety") {
        const stars = c => (c.safety && c.safety.stars_adult != null ? Number(c.safety.stars_adult) : null);
        const bags = c => (Number(c.airbags) || 0);
        cmp = (a, b) => cmpNullLast(stars(recs[a]), stars(recs[b]), -1) || (stars(recs[a]) == null ? 0 : bags(recs[b]) - bags(recs[a]));
    } else {
        return idx;
    }
    return idx.sort((a, b) => cmp(a, b) || a - b);
}

// the one-line caveat under the toolbar when a sort mixes things that are not strictly alike
function sortNote(recs, key) {
    if (key === "mileage" && new Set(recs.map(r => efficiency(r).kind)).size > 1) {
        return "Petrol and diesel cars sort by kmpl, CNG by km/kg and electric cars by range, each in its own group.";
    }
    if (key === "safety" && new Set(recs.filter(r => r.safety && r.safety.stars_adult != null).map(r => r.safety.testing_body)).size > 1) {
        return "Global NCAP and Bharat NCAP stars are sorted together, but the tests differ.";
    }
    return "";
}

// segmented control from 600px, select below; both are in the page and drive the same sort
function buildSortControl() {
    const id = ++sortSeq;
    const radios = SORT_OPTIONS.map(o => `<input type="radio" name="sort-${id}" id="sort-${id}-${o.key}" value="${o.key}" data-sort-key${o.key === "best" ? " checked" : ""}><label for="sort-${id}-${o.key}">${o.label}</label>`).join("");
    const options = SORT_OPTIONS.map(o => `<option value="${o.key}">${o.label}</option>`).join("");
    return `<fieldset class="sort-seg"><legend>Sort</legend><div class="sort-opts">${radios}</div></fieldset>`
        + `<label class="sort-select"><span>Sort</span><select data-sort-select>${options}</select></label>`;
}

function applySort(turn, key) {
    if (!SORT_KEYS.includes(key)) return;
    const box = turn.querySelector("[data-turn-body]");
    const recs = box && sortableRecs.get(box);
    const cards = turn.querySelector(".cards");
    if (!recs || !cards) return;
    // move the existing nodes instead of redrawing: open detail panels and expanded reviews stay as they are
    const byIndex = {};
    cards.querySelectorAll(":scope > article.car").forEach(c => { byIndex[c.dataset.rankIndex] = c; });
    sortCars(recs, key).forEach(i => { if (byIndex[i]) cards.appendChild(byIndex[i]); });
    cards.dataset.sort = key;
    showTurnCount(turn, key);
    turn.querySelectorAll("input[data-sort-key]").forEach(r => { r.checked = r.value === key; });
    turn.querySelectorAll("select[data-sort-select]").forEach(sel => { sel.value = key; });
    const note = turn.querySelector("[data-sort-note]");
    if (note) {
        note.textContent = sortNote(recs, key);
        note.hidden = !note.textContent;
    }
    // the shareable link carries the order; the address bar follows only the latest search
    const suffix = key === "best" ? "" : `&sort=${key}`;
    const copy = turn.querySelector("[data-copy-link]");
    if (copy) copy.dataset.copyLink = location.origin + searchUrl(turn.dataset.q || "", turn.dataset.drop ? turn.dataset.drop.split(",") : []) + suffix;
    const turns = document.querySelectorAll("[data-turn]");
    if (turns[turns.length - 1] === turn) {
        const params = new URLSearchParams(location.search);
        if (key === "best") params.delete("sort"); else params.set("sort", key);
        window.history.replaceState(window.history.state, "", `${location.pathname}?${params}`);
    }
    setSearchStatus(`Sorted by ${SORT_OPTIONS.find(o => o.key === key).said}.`);
    renderCompareTray();
}

// Pure: true when a search with 2+ cars and at least one requirement has every car meeting every one of them (nothing unmet, nothing
// unverified). The turn then says so once and the cards drop their own "Meets all your requirements".
function allMeetEveryRequirement(recs, hard, personalised) {
    return personalised !== false && hard > 0 && recs.length >= 2
        && recs.every(c => !(c.violations || []).length && !(c.not_verified || []).length);
}

function buildAllMeetLine(n) {
    return `<p class="all-meet">${ICONS.check}<span>All ${n} meet every requirement</span></p>`;
}

// Pure: the line under a turn's heading, "8 cars · sorted by best match" ("8 closest cars · ..." when the search was relaxed).
// A single car has nothing to sort.
function turnCountText(n, relaxed, sortKey) {
    const noun = `${relaxed ? "closest " : ""}${n === 1 ? "car" : "cars"}`;
    if (n < 2) return `${n} ${noun}`;
    const opt = SORT_OPTIONS.find(o => o.key === sortKey) || SORT_OPTIONS[0];
    return `${n} ${noun} · sorted by ${opt.said}`;
}

// one quiet line per page when the cited-explanations call failed (reason set, status "fallback"); never when the
// feature is off (no rag block) or when the call worked and the checker only dropped some cars
const RAG_NO_STATUS_REASONS = new Set(["off", "disabled", "no_cars"]);
function buildRagStatusLine(data) {
    const rag = data && data.rag;
    if (!rag || rag.status !== "fallback" || !rag.reason || RAG_NO_STATUS_REASONS.has(rag.reason)) return "";
    return ragStatusLine(RAG_FAILED_TEXT);
}

const RAG_FAILED_TEXT = "Explanations with numbered sources are unavailable right now, so each car shows its standard summary.";
const RAG_WAITING_TEXT = "Writing explanations with numbered sources…";
function ragStatusLine(text) {
    return `<p class="why-rag-note rag-status" role="status">${ICONS.info}<span>${text}</span></p>`;
}

// the waiting line while a deferred answer is on its way (data.rag.status "deferred")
function buildRagWaitingLine(data) {
    return data && data.rag && data.rag.status === "deferred" ? ragStatusLine(RAG_WAITING_TEXT) : "";
}

const v3Render = new WeakMap();   // result box -> what buildV3Card needs again, so one card can be redrawn with its explanation
let explainSeq = 0;               // a late /explain answer is ignored when a newer search or explain has started

// Deferred mode: /predict came back with rag.status "deferred". Ask POST /explain for the cited text of the shown cars,
// then swap each passing car's "Why this car" block (the card is drawn again with the same builder; the open specs panel,
// expanded reviews and compare state carry over). Re-sorting moves nodes only, and the text lives on the rec objects, so it stays.
async function fetchDeferredExplanations(box, data, query, drop) {
    const rag = data && data.rag;
    if (!rag || rag.status !== "deferred" || !Array.isArray(rag.ids) || !rag.ids.length) return;
    const recs = sortableRecs.get(box);
    const mine = ++explainSeq;
    box.dataset.explainSeq = String(mine);
    const current = () => box.isConnected && box.dataset.explainSeq === String(mine) && sortableRecs.get(box) === recs;
    const setLine = text => {
        const line = box.querySelector(".rag-status");
        if (!line) return;
        if (text) line.querySelector("span").textContent = text; else line.remove();
    };
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 35000);
    try {
        const response = await fetch("/explain", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(drop && drop.length ? { query, ids: rag.ids, drop } : { query, ids: rag.ids }),
            signal: controller.signal
        });
        const out = await response.json();
        if (!current()) return;
        if (!response.ok || !out.rag || out.rag.status !== "ok") { setLine(RAG_FAILED_TEXT); return; }
        setLine("");
        applyExplanations(box, recs, out.explanations || {}, (out.rag && out.rag.cars) || {});
        linkCarTitles(box, query, drop);
        // the explanations now live on the recs (data.recommendations); mark the answer done and keep it, so Back shows them without asking again
        data.rag = { status: "ok", ids: rag.ids };
        cachePut(query, drop, data);
    } catch (error) {
        if (current()) setLine(RAG_FAILED_TEXT);
    } finally {
        clearTimeout(timer);
    }
}

// On restore (Back, reload) the saved turns come back one after another, so their /explain calls are queued one at a time
let explainChain = Promise.resolve();
function requestExplanations(box, data, query, drop, queued) {
    if (!queued) return fetchDeferredExplanations(box, data, query, drop);
    explainChain = explainChain.then(() => box.isConnected ? fetchDeferredExplanations(box, data, query, drop) : undefined);
    return explainChain;
}

// Where the focused element sits in a card, so the same element can be found in the redrawn card. The redrawn card adds
// source and citation links, so a bare tag + index can land on another link; match by the most specific thing first:
// id, then a data-* attribute, then a link's href or a button's trimmed text (then the index among those), and only then tag + index.
function spotMatches(root, spot) {
    if (spot.kind === "id") return [...root.querySelectorAll(`[id="${CSS.escape(spot.key)}"]`)];
    if (spot.kind === "a") return [...root.querySelectorAll("a")].filter(x => x.getAttribute("href") === spot.key);
    if (spot.kind === "button") return [...root.querySelectorAll("button")].filter(x => x.textContent.trim() === spot.key);
    return [...root.querySelectorAll(spot.key)];
}

function focusSpot(card, el) {
    if (!el || !card.contains(el)) return null;
    const tag = el.tagName.toLowerCase();
    let spot;
    const attr = el.id ? null : [...el.attributes].find(a => a.name.startsWith("data-"));
    if (el.id) spot = { kind: "id", key: el.id };
    else if (attr) spot = { kind: "sel", key: `[${attr.name}${attr.value ? `="${CSS.escape(attr.value)}"` : ""}]` };
    else if (tag === "a" && el.hasAttribute("href")) spot = { kind: "a", key: el.getAttribute("href") };
    else if (tag === "button" && el.textContent.trim()) spot = { kind: "button", key: el.textContent.trim() };
    else spot = { kind: "sel", key: tag };
    spot.idx = spotMatches(card, spot).indexOf(el);
    return spot;
}

// On a turn where some cards show cited text, a card with the standard summary says why. `kind` is "failed" (the call judged this
// car's text and it did not pass the source check) or "none" (no verdict for it, e.g. never attempted). Never used when no card
// on the turn is cited or when the whole call failed: the page-level line covers those.
function ragFallbackNote(kind) {
    const text = kind === "failed" ? "Standard summary: the AI text for this car didn't pass the source check."
        : "Standard summary: no checked AI text for this car.";
    return `<p class="why-rag-note" data-rag-fallback>${ICONS.info}<span>${text}</span></p>`;
}

// Pure (testable): puts the cited text on the recs that have it and, only when at least one rec on the turn is cited, marks the
// others with rag_fallback ("failed" | "none"). Returns the indexes of the recs that changed. Both live on the rec, like the text.
function markRagText(recs, explanations, ragCars = {}) {
    const fresh = car => { const e = explanations[String(car.variant_id)]; return Boolean(e && Array.isArray(e.sentences) && e.sentences.length); };
    const anyCited = recs.some(car => car.explanation_rag || fresh(car));   // inline mode: /predict already put the text on the recs
    const changed = [];
    recs.forEach((car, i) => {
        if (car.explanation_rag) return;
        if (fresh(car)) {
            car.explanation_rag = explanations[String(car.variant_id)];
            changed.push(i);
        } else if (anyCited && !car.rag_fallback) {
            const verdict = ragCars[String(car.variant_id)];
            car.rag_fallback = verdict && verdict.passed === false ? "failed" : "none";
            changed.push(i);
        }
    });
    return changed;
}

// ragCars: the /explain answer's rag.cars ({variant id: {passed, reasons}}), used only to tell "failed the check" from "no verdict"
function applyExplanations(box, recs, explanations, ragCars = {}) {
    const ctx = v3Render.get(box);
    if (!ctx) return;
    const cards = box.querySelector(".cards");
    const changedIdx = new Set(markRagText(recs, explanations, ragCars));
    recs.forEach((car, i) => {
        const changed = changedIdx.has(i);
        if (!changed) return;
        const old = cards && cards.querySelector(`:scope > article.car[data-rank-index="${i}"]`);
        if (!old) return;
        const holder = document.createElement("div");
        holder.innerHTML = buildV3Card(car, i, ctx.hard, ctx.personalised, ctx.intent, ctx.allMeet).trim();
        const fresh = holder.firstElementChild;
        const oldDetail = old.querySelector("[data-detail]"), newDetail = fresh.querySelector("[data-detail]");
        if (oldDetail && newDetail && oldDetail.getAttribute("aria-expanded") === "true") {
            newDetail.setAttribute("aria-expanded", "true");
            newDetail.setAttribute("aria-controls", oldDetail.getAttribute("aria-controls") || "");
            newDetail.textContent = oldDetail.textContent;
        }
        const wasOpen = old.dataset.reviews === "expanded";
        const oldReasons = old.querySelector("[data-reasons-toggle]"), newReasons = fresh.querySelector("[data-reasons-toggle]");
        const reasonsOpen = Boolean(oldReasons && oldReasons.getAttribute("aria-expanded") === "true");
        const spot = focusSpot(old, document.activeElement);
        old.replaceWith(fresh);
        const toggle = fresh.querySelector("[data-reviews-toggle]");
        if (wasOpen && toggle) toggleReviews(toggle);
        if (reasonsOpen && newReasons) toggleReasons(newReasons);
        if (spot) {
            const target = spotMatches(fresh, spot)[spot.idx] || fresh.querySelector("a, button");
            if (target) target.focus({ preventScroll: true });
        }
    });
    syncCompareButtons(box);
}

function renderV3Results(box, data, banner, link) {
    const recs = data.recommendations || [];
    const { hard } = understoodChips(data);
    const personalised = data.personalised;
    const allMeet = allMeetEveryRequirement(recs, hard, personalised);
    // inline mode: /predict's own rag block already holds the verdicts, so cards left on the standard summary get their note here
    if (data.rag && data.rag.status === "ok") markRagText(recs, {}, data.rag.cars || {});
    sortableRecs.set(box, recs);
    v3Render.set(box, { hard, personalised, intent: data.intent, allMeet });
    box.innerHTML = banner + buildRelaxedNotice(data) + buildQueryEcho(data) + buildRagStatusLine(data) + buildRagWaitingLine(data) + buildResultsToolbar(data, link, recs.length >= 2)
        + (allMeet ? buildAllMeetLine(recs.length) : "")
        + `<div class="cards" data-sort="best">${recs.map((car, i) => buildV3Card(car, i, hard, personalised, data.intent, allMeet)).join("")}</div>`
        + buildSourcesFooter(recs, data);
    const turn = box.closest && box.closest("[data-turn]");
    if (turn) {
        turn.dataset.count = String(recs.length);
        turn.dataset.relaxed = data.relaxation ? "1" : "";
        showTurnCount(turn, "best");
    }
}

function showTurnCount(turn, sortKey) {
    const el = turn.querySelector("[data-turn-count]");
    if (!el) return;
    const n = Number(turn.dataset.count) || 0;
    el.textContent = n ? turnCountText(n, Boolean(turn.dataset.relaxed), sortKey) : "";
    el.hidden = !n;
}

// --- car detail (inline panel under a card, and the /car/<make>/<model> permalink page) ---
// One component: renderDetail() draws GET /api/car/... for both. The inline panel is short: Summary, Key specs and a
// "Full details" link. The car page runs: Summary, (reviewers, owners and caveats when opened from a search),
// Specifications, Safety, Warranty (for the selected variant), then Variants, the data stamp and actions.
const DETAIL_SPEC_GROUPS = ["Engine & performance", "Dimensions & capacity", "Comfort & convenience", "Technology"];

function detailUrl(base, opts) {
    const params = new URLSearchParams();
    if (opts.q) params.set("q", opts.q);
    if (opts.drop && opts.drop.length) params.set("drop", opts.drop.join(","));
    if (opts.variantId) params.set("variant_id", opts.variantId);
    const query = params.toString();
    return `${base}/${encodeURIComponent(opts.make)}/${encodeURIComponent(opts.model)}${query ? "?" + query : ""}`;
}

function specList(items) {
    const shown = items.filter(i => i.status !== "not_applicable" || i.note);
    if (!shown.length) return "";
    return `<dl class="spec-list">` + shown.map(i => `<div><dt>${escapeHtml(i.label)}</dt><dd>${
        i.status === "ok" ? escapeHtml(i.value_display)
            : i.note ? `<span class="not-verified">${escapeHtml(i.note)}</span>`
            : '<span class="not-verified">Not verified</span>'
    }</dd></div>`).join("") + `</dl>`;
}

function variantMileage(v) {
    const m = v.mileage_display;
    return m.value || "Not verified";
}

const VARIANT_ROWS_SHOWN = 8;

function plural(n, word) {
    return `${n} ${word}${n === 1 ? "" : "s"}`;
}

// With a search that matches some variants, every matching row is shown (plus the selected variant, if it is not one of them) and
// one button reveals the others; a legend line says what the tint means. Without a search, the table opens on the first
// VARIANT_ROWS_SHOWN rows by price, the selected variant always among them. All rows are in the HTML; the extra ones are hidden.
function buildVariantsTable(data, hasQuery) {
    const rows = [...data.variants].sort((a, b) =>
        (b.matches_query - a.matches_query) || ((a.price || 0) - (b.price || 0)) || (a.variant_id - b.variant_id));
    const matching = rows.filter(v => v.matches_query).length;
    const matchMode = hasQuery && matching > 0;
    const selectedRow = rows.find(v => v.variant_id === data.selected_variant_id);
    let visible = matchMode ? rows.filter(v => v.matches_query) : rows.slice(0, VARIANT_ROWS_SHOWN);
    if (selectedRow && !visible.includes(selectedRow)) visible = matchMode ? [...visible, selectedRow] : [...visible.slice(0, VARIANT_ROWS_SHOWN - 1), selectedRow];
    const hiddenCount = rows.length - visible.length;
    const note = hasQuery
        ? (matching ? `${matching} of ${rows.length} variants match your search.` : `None of the ${rows.length} variants match your search.`)
        : `${rows.length} variants.`;
    const showOthers = `Show the other ${plural(hiddenCount, "variant")}`;
    const toggle = hiddenCount > 0
        ? `<button type="button" class="btn btn-quiet variants-toggle" data-variants-toggle data-total="${rows.length}" data-match-mode="${matchMode}" aria-expanded="false" aria-controls="variants-table">${matchMode ? showOthers : `Show all ${rows.length} variants`}</button>` : "";
    const legend = matchMode ? '<p class="variants-legend"><span class="legend-swatch" aria-hidden="true"></span>Tinted rows match your search</p>' : "";
    return `<p class="detail-note">${note} Select a variant to see its specifications.</p>
        ${legend}
        <p class="pick-status" id="pick-status" role="status"></p>
        <div class="table-wrap${matchMode ? " table-wrap--all" : ""}" id="variants-table" tabindex="0" role="region" aria-label="Variants">
        <table class="variants">
            <thead><tr><th scope="col">Variant</th><th scope="col">Price</th><th scope="col">Gearbox</th><th scope="col">Fuel</th><th scope="col">Mileage</th></tr></thead>
            <tbody>${rows.map(v => {
                const selected = v.variant_id === data.selected_variant_id;
                return `<tr data-variant-id="${v.variant_id}" class="${v.matches_query ? "is-match" : ""}${selected ? " is-selected" : ""}"${selected ? ' aria-current="true"' : ""}${visible.includes(v) ? "" : " data-extra hidden"}>
                    <td><button type="button" class="variant-pick" data-variant-id="${v.variant_id}" aria-pressed="${selected}">${escapeHtml(v.variant)}</button>${v.matches_query ? '<span class="sr-only"> (matches your search)</span>' : ""}</td>
                    <td class="variant-meta" data-label="Price">${formatPrice(v.price)}</td>
                    <td class="variant-meta" data-label="Gearbox">${escapeHtml(v.transmission_label)}</td>
                    <td class="variant-meta" data-label="Fuel">${escapeHtml(v.fuel_label)}</td>
                    <td class="variant-meta" data-label="Mileage">${escapeHtml(variantMileage(v))}</td>
                </tr>`;
            }).join("")}</tbody>
        </table></div>${toggle}`;
}

function toggleVariants(button) {
    const expand = button.getAttribute("aria-expanded") !== "true";
    const wrap = button.parentElement.querySelector(".table-wrap");
    const matchMode = button.dataset.matchMode === "true";
    const extra = wrap.querySelectorAll("tr[data-extra]");
    button.setAttribute("aria-expanded", String(expand));
    extra.forEach(tr => { tr.hidden = !expand; });
    button.textContent = expand ? (matchMode ? "Show matching only" : `Show first ${VARIANT_ROWS_SHOWN}`)
        : (matchMode ? `Show the other ${plural(extra.length, "variant")}` : `Show all ${button.dataset.total} variants`);
    if (!expand) wrap.scrollTop = 0;
}

function buildSafetySection(data) {
    const group = data.specs.find(g => g.group === "Safety");
    const s = data.safety;
    const rating = s
        ? `<p class="ncap">${ICONS.star}<span><strong>${s.stars_adult}-star</strong> adult${s.stars_child != null ? ` · <strong>${s.stars_child}-star</strong> child` : ""} · ${escapeHtml(s.testing_body)}${s.year ? ` (${s.year})` : ""}</span></p>`
        : `<p class="ncap ncap--none">${ICONS.info}<span>${NO_RATING_LABEL}</span></p>`;
    return rating + (group ? specList(group.items) : "");
}

// what the inline panel shows of the selected variant
const KEY_SPEC_LABELS = ["Engine", "Power", "Gearbox", "Fuel", "Mileage (ARAI)", "CNG mileage (ARAI)", "Range (claimed)",
    "Seats", "Boot space", "Airbags", "Sunroof", "ADAS"];

function keySpecs(data) {
    const items = data.specs.flatMap(g => g.items)
        .filter(i => i.status !== "not_applicable" && KEY_SPEC_LABELS.includes(i.label))
        .sort((a, b) => KEY_SPEC_LABELS.indexOf(a.label) - KEY_SPEC_LABELS.indexOf(b.label));
    return specList(items);
}

// the selected variant's name and price, as the line above its specs
function selectedNote(data) {
    const selected = data.variants.find(v => v.variant_id === data.selected_variant_id);
    return selected ? `For <strong>${escapeHtml(selected.variant)}</strong> · ${formatPrice(selected.price)}` : "";
}

// Specifications, Safety and Warranty for the selected variant: the part that is redrawn when another variant is picked
function buildSpecRegion(data, sh, sub) {
    const specGroups = data.specs.filter(g => DETAIL_SPEC_GROUPS.includes(g.group))
        .map(g => { const list = specList(g.items); return list ? `<div class="spec-group"><${sub}>${escapeHtml(g.group)}</${sub}>${list}</div>` : ""; })
        .join("");
    const warranty = data.specs.find(g => g.group === "Warranty");
    return `<section class="detail-section" id="detail-specifications"><${sh}>Specifications</${sh}>
            <p class="detail-note">${selectedNote(data)} · <a class="detail-jump" href="#detail-variants">Change variant ↓</a></p>
            <div class="spec-groups">${specGroups}</div></section>
        <section class="detail-section" id="detail-safety"><${sh}>Safety</${sh}>${buildSafetySection(data)}</section>
        <section class="detail-section"><${sh}>Warranty</${sh}>${warranty ? specList(warranty.items) : ""}
            <p class="detail-note">${warranty && warranty.items.some(i => i.status === "ok")
                ? "From the manufacturer's brochure. Confirm the terms with the dealer."
                : "We couldn't verify this car's warranty from a brochure; check with the dealer."}</p></section>`;
}

// the same blocks as a result card's expanded panel, for a car page opened from a search; its headings sit under the page's h2
function buildReviewsSection(reviews, hasQuery = true) {
    if (!reviews) return "";
    // without a search the "for this search" in the empty-state lines would be wrong
    const h3 = html => html.replace(/<h4>/g, "<h3>").replace(/<\/h4>/g, "</h3>").replace(hasQuery ? /$^/ : / for this search\./g, ".");
    return `<section class="detail-section detail-reviews" id="detail-reviews"><h2>What reviewers and owners say</h2>
        ${buildRatingsLine(reviews)}
        <div class="evi-grid">${h3(buildExpertBlock(reviews))}${h3(buildOwnerBlock(reviews))}</div>
        ${h3(buildCaveats(reviews))}</section>`;
}

function renderDetail(data, opts) {
    const hasQuery = Boolean(opts.q);
    const selectedId = data.selected_variant_id;
    const permalink = location.origin + detailUrl("/car", { ...opts, variantId: selectedId });
    const summary = `<section class="detail-section"${opts.standalone ? ' id="detail-summary"' : ""}><${opts.standalone ? "h2" : "h3"}>Summary</${opts.standalone ? "h2" : "h3"}><p class="detail-summary">${escapeHtml(data.summary)}</p></section>`;
    if (!opts.standalone) {
        // the inline panel: Summary, Key specs and the way to the whole page, carrying this search and variant
        // selectedId is the variant the panel is showing: the card's own (asked for in opts), or one the user picked
        const full = detailUrl("/car", { ...opts, variantId: selectedId });
        return `${summary}
        <section class="detail-section"><h3>Key specs</h3><p class="detail-note">${selectedNote(data)}</p>${keySpecs(data)}</section>
        <footer class="detail-foot">
            ${buildDataStamp(data)}
            <div class="detail-actions"><a class="btn btn-primary detail-full" href="${escapeHtml(full)}">Full details →</a></div>
        </footer>`;
    }
    const range = data.price_range
        ? (data.price_range.min === data.price_range.max ? formatPrice(data.price_range.min)
            : `${formatPrice(data.price_range.min)} – ${formatPrice(data.price_range.max)}`)
        : "";
    const head = `
        <header class="detail-hero">
            <figure class="detail-photo"><img src="${escapeHtml(data.image)}" alt="${escapeHtml(data.make + " " + data.model)}">
                ${data.image_attribution ? `<figcaption>Image: ${escapeHtml(data.image_attribution)}</figcaption>` : ""}</figure>
            <div>
                <h1>${escapeHtml(data.make)} ${escapeHtml(data.model)}</h1>
                ${range ? `<p class="detail-range">${range} <span>ex-showroom</span></p>` : ""}
                ${hasQuery ? `<p class="detail-note">For your search “${escapeHtml(opts.q)}”</p>` : ""}
                <div class="detail-compare">${buildCarCompareButton(data)}<p class="compare-status" id="search-status" role="status"></p></div>
            </div>
        </header>`;
    const reviews = buildReviewsSection(data.reviews, hasQuery);
    return `${head}
        ${buildSectionMenu(Boolean(reviews))}
        ${summary}
        ${reviews}
        <div class="detail-specs" id="detail-specs" tabindex="-1">${buildSpecRegion(data, "h2", "h3")}</div>
        <section class="detail-section variants-block" id="detail-variants"><h2>Variants</h2>${buildVariantsTable(data, hasQuery)}</section>
        <footer class="detail-foot">
            ${buildDataStamp(data)}
            <div class="detail-actions">
                <button type="button" class="btn btn-quiet" data-copy-link="${escapeHtml(permalink)}">Copy link</button>
                <a class="btn btn-primary" href="${escapeHtml(data.cardekho_link)}" target="_blank" rel="noopener noreferrer">Check on-road price ${ICONS.external}<span class="sr-only">(opens CarDekho in a new tab)</span></a>
            </div>
        </footer>`;
}

// "Add to compare" for the selected variant: the results page's own button (same data attributes, state and tray), with its own words
function carCompareAttrs(data) {
    const v = data.variants.find(x => x.variant_id === data.selected_variant_id);
    if (!v) return null;
    const name = `${data.make} ${data.model}`;
    return { id: v.variant_id, name, model: data.model, variant: v.variant, label: `Compare ${name} ${v.variant}`.trim() };
}

function buildCarCompareButton(data) {
    const a = carCompareAttrs(data);
    if (!a) return "";
    return `<button type="button" class="btn btn-quiet btn-compare" data-compare="${escapeHtml(a.id)}" data-compare-name="${escapeHtml(a.name)}" data-compare-model="${escapeHtml(a.model)}" data-compare-variant="${escapeHtml(a.variant)}" data-compare-label="Add to compare" aria-label="${escapeHtml(a.label)}" aria-pressed="false"><span class="compare-text">Add to compare</span></button>`;
}

// the button follows the variant picker
function updateCarCompareButton(body, data) {
    const btn = body.querySelector("[data-compare]");
    const a = carCompareAttrs(data);
    if (!btn || !a) return;
    btn.dataset.compare = a.id;
    btn.dataset.compareVariant = a.variant;
    btn.setAttribute("aria-label", a.label);
    syncCompareButtons(body);
}

// --- section menu: Summary · Reviews · Specs · Safety · Variants (only the sections the page has) ---
function buildSectionMenu(hasReviews) {
    const items = [["detail-summary", "Summary"], ...(hasReviews ? [["detail-reviews", "Reviews"]] : []),
        ["detail-specifications", "Specs"], ["detail-safety", "Safety"], ["detail-variants", "Variants"]];
    return `<nav class="section-menu" aria-label="On this page"><ul>${items.map(([id, label]) =>
        `<li><a href="#${id}" data-section-link="${id}">${label}</a></li>`).join("")}</ul></nav>`;
}

let sectionObserver = null;

// Highlights the link of the section in the reading band under the sticky bars. Called again whenever the spec sections are redrawn.
function initSectionMenu(body) {
    const nav = body.querySelector(".section-menu");
    if (sectionObserver) { sectionObserver.disconnect(); sectionObserver = null; }
    if (!nav) return;
    const header = document.querySelector(".site-header");
    const headerH = header ? header.offsetHeight : 64;
    const top = headerH + nav.offsetHeight;
    document.documentElement.style.setProperty("--site-header-h", `${headerH}px`);
    document.documentElement.style.setProperty("--sticky-top", `${top}px`);
    const links = [...nav.querySelectorAll("[data-section-link]")];
    const sections = links.map(a => document.getElementById(a.dataset.sectionLink)).filter(Boolean);
    const inBand = new Set();
    const setActive = id => {
        links.forEach(a => {
            const on = a.dataset.sectionLink === id;
            if (on) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
        });
        const cur = links.find(a => a.dataset.sectionLink === id);
        if (cur && nav.scrollWidth > nav.clientWidth) {   // the strip scrolls sideways on phones: keep the current link in view, without moving the page
            nav.scrollTo({ left: cur.offsetLeft - (nav.clientWidth - cur.offsetWidth) / 2, behavior: prefersReducedMotion() ? "auto" : "smooth" });
        }
    };
    nav.onclick = e => { const a = e.target.closest("[data-section-link]"); if (a) setActive(a.dataset.sectionLink); };
    if (typeof IntersectionObserver === "undefined") return setActive(links[0].dataset.sectionLink);
    sectionObserver = new IntersectionObserver(entries => {
        entries.forEach(en => { if (en.isIntersecting) inBand.add(en.target.id); else inBand.delete(en.target.id); });
        const last = sections.filter(el => inBand.has(el.id)).pop();
        if (last) setActive(last.id);
        else if (sections[0] && sections[0].getBoundingClientRect().top > top) setActive(sections[0].id);   // above the first section: Summary
    }, { rootMargin: `-${top + 8}px 0px -55% 0px`, threshold: 0 });
    sections.forEach(el => sectionObserver.observe(el));
    setActive(links[0].dataset.sectionLink);
}

// an unknown make/model: retrying cannot help, so say so and offer a search
function notFoundState(standalone) {
    const h = standalone ? "h1" : "h3";
    return `<div class="state"><${h}>We don't have that car</${h}><p>It may be discontinued or the link is wrong.</p><p><a class="btn btn-primary" href="/recommend">Search cars</a></p></div>`;
}

// fills `body` with the detail for opts {make, model, q, drop, variantId, standalone}
async function loadDetail(body, opts) {
    body.setAttribute("aria-busy", "true");
    if (!body.innerHTML.trim()) body.innerHTML = `<div class="loading" role="status"><span class="spinner" aria-hidden="true"></span>Loading details…</div>`;
    try {
        const response = await fetch(detailUrl("/api/car", opts));
        const data = await response.json();
        if (response.status === 404) {
            body.innerHTML = notFoundState(opts.standalone);
            if (opts.standalone) document.title = "Car not found | CarRec";
            body.removeAttribute("aria-busy");
            return;
        }
        if (!response.ok) throw new Error(data.error || "not found");
        body.innerHTML = renderDetail(data, opts);
        body.dataset.selected = data.selected_variant_id;
        if (opts.standalone) {
            document.title = `${data.make} ${data.model} | CarRec`;
            initSectionMenu(body);
            refreshCompare();
        }
    } catch (error) {
        body.innerHTML = errorState("We couldn't load the details for this car. Please try again.");
    }
    body.removeAttribute("aria-busy");
}

// Picking a variant on the car page: the row shows it is working at once (aria-busy and a small spinner), only the
// Specifications, Safety and Warranty sections are redrawn, focus stays on the row's button, the URL gains variant_id and one
// status line says what is shown. The latest pick wins; a failure clears the busy state and says so in the status line.
let pickSeq = 0;

function clearPickBusy(body) {
    body.querySelectorAll("tr[aria-busy]").forEach(tr => {
        tr.removeAttribute("aria-busy");
        const spin = tr.querySelector(".spinner"); if (spin) spin.remove();
    });
    const region = body.querySelector("#detail-specs"); if (region) region.removeAttribute("aria-busy");
}

async function pickVariant(body, opts, row) {
    const id = Number(row.dataset.variantId);
    if (String(id) === body.dataset.selected) return;
    const seq = ++pickSeq;
    const control = row.querySelector(".variant-pick");
    const name = control.textContent.trim();
    const status = body.querySelector("#pick-status"), region = body.querySelector("#detail-specs");
    clearPickBusy(body);
    row.setAttribute("aria-busy", "true");
    row.firstElementChild.insertAdjacentHTML("afterbegin", '<span class="spinner spinner--sm" aria-hidden="true"></span>');
    region.setAttribute("aria-busy", "true");
    status.className = "pick-status";
    status.textContent = `Loading specs for ${name}…`;
    control.focus({ preventScroll: true });
    try {
        // the search is left out of the request: the spec sections do not depend on it, and without it the server skips re-running the ranking
        const response = await fetch(detailUrl("/api/car", { make: opts.make, model: opts.model, variantId: id }));
        const data = await response.json();
        if (seq !== pickSeq) return;
        if (!response.ok) throw new Error(data.error || "not found");
        region.innerHTML = buildSpecRegion(data, "h2", "h3");
        body.dataset.selected = data.selected_variant_id;
        updateCarCompareButton(body, data);
        initSectionMenu(body);
        body.querySelectorAll("tr[data-variant-id]").forEach(tr => {
            const on = Number(tr.dataset.variantId) === data.selected_variant_id;
            tr.classList.toggle("is-selected", on);
            if (on) tr.setAttribute("aria-current", "true"); else tr.removeAttribute("aria-current");
            tr.querySelector(".variant-pick").setAttribute("aria-pressed", String(on));
        });
        opts.variantId = id;
        try { history.replaceState(history.state, "", detailUrl("/car", opts)); } catch (e) { /* the page still works without it */ }
        status.innerHTML = `Showing specs for ${escapeHtml(name)} <a href="#detail-specs" data-jump-specs>Jump to specs ↓</a>`;
    } catch (error) {
        if (seq !== pickSeq) return;
        status.className = "pick-status pick-status--error";
        status.textContent = `Couldn't load the specs for ${name}. Select it again to retry.`;
    } finally {
        if (seq === pickSeq) {
            clearPickBusy(body);
            control.focus({ preventScroll: true });
        }
    }
}

function bindVariantPicks(body, opts) {
    body.addEventListener("click", e => {
        const toggle = e.target.closest("[data-variants-toggle]");
        if (toggle) return toggleVariants(toggle);
        const jump = e.target.closest("[data-jump-specs]");
        if (jump) {
            e.preventDefault();
            const region = body.querySelector("#detail-specs");
            region.scrollIntoView({ block: "start", behavior: prefersReducedMotion() ? "auto" : "smooth" });
            return region.focus({ preventScroll: true });
        }
        const row = e.target.closest("tr[data-variant-id]");
        if (!row || e.target.closest("a")) return;
        pickVariant(body, opts, row);
    });
}

const DETAIL_LABEL = "Specs & variants";

function toggleDetail(button) {
    const card = button.closest("article.car");
    const turn = card.closest("[data-turn]");
    const open = card.nextElementSibling && card.nextElementSibling.matches(".detail") ? card.nextElementSibling : null;
    const close = (panel, btn) => {
        btn.setAttribute("aria-expanded", "false");
        btn.textContent = DETAIL_LABEL;
        panel.classList.remove("open");
        const remove = () => panel.remove();
        if (prefersReducedMotion()) remove(); else setTimeout(remove, 350);
    };
    if (open) return close(open, button);

    // one open panel per turn
    turn.querySelectorAll(".cards > .detail").forEach(p => close(p, p.previousElementSibling.querySelector("[data-detail]")));

    const id = `detail-${turn.dataset.turn}-${[...card.parentElement.children].indexOf(card)}`;
    card.insertAdjacentHTML("afterend", `<section class="detail" id="${id}" aria-label="Details: ${escapeHtml(card.getAttribute("aria-label"))}">
        <div class="detail-clip"><div class="detail-body"></div></div></section>`);
    const panel = card.nextElementSibling;
    button.setAttribute("aria-expanded", "true");
    button.setAttribute("aria-controls", id);
    button.textContent = "Hide specs & variants";
    requestAnimationFrame(() => panel.classList.add("open"));
    const opts = {
        make: card.dataset.makeSlug, model: card.dataset.modelSlug,
        q: turn.dataset.q, drop: turn.dataset.drop ? turn.dataset.drop.split(",") : [],
        variantId: Number(card.dataset.variantId) || null   // the panel shows the card's own variant, so "Full details" opens the same one
    };
    const body = panel.querySelector(".detail-body");
    loadDetail(body, opts);
}

// /car/<make_slug>/<model_slug>?q=&drop=&variant_id=
function initCarPage() {
    const [, , make, model] = location.pathname.split("/");
    const params = new URLSearchParams(location.search);
    const opts = {
        make: decodeURIComponent(make || ""), model: decodeURIComponent(model || ""),
        q: params.get("q") || "", drop: (params.get("drop") || "").split(",").filter(Boolean),
        variantId: Number(params.get("variant_id")) || null, standalone: true
    };
    const body = document.getElementById("car-detail");
    body.addEventListener("click", e => {
        const copy = e.target.closest("[data-copy-link]");
        if (copy) copyLink(copy);
        const compare = e.target.closest("[data-compare]");
        if (compare) onCompareButton(compare);
    });
    bindVariantPicks(body, opts);
    loadDetail(body, opts);
}

// 🆕 NEW CARS HANDLER
// Results are a thread of turns: every search (top box, follow-up box, chip or hint) appends a turn
// below the previous ones. v1: each query is independent; nothing carries over between turns.
// The latest search also lives in the URL (?q=<query>&drop=<key>,<key>) for sharing and back/forward.
const MAX_TURNS = 10;
let turnCount = 0;

function searchUrl(q, drop, sort) {
    const params = new URLSearchParams({ q });
    if (drop.length) params.set("drop", drop.join(","));
    if (sort && sort !== "best") params.set("sort", sort);   // only when re-opening a shared link; a new search starts at best match
    return `${location.pathname}?${params}`;
}

function searchFromUrl() {
    const params = new URLSearchParams(location.search);
    const drop = (params.get("drop") || "").split(",").filter(Boolean);
    const sort = params.get("sort") || "";
    return { q: params.get("q") || "", drop, sort: SORT_KEYS.includes(sort) ? sort : "" };   // unknown values are ignored
}

function prefersReducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function scrollToTurn(turn) {
    turn.querySelector("[data-turn-heading]").scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
}

function sendQuery(event) {
    if (event) event.preventDefault();
    return runSearch(document.getElementById("userQuery").value, []);
}

function sendFollowup(event) {
    if (event) event.preventDefault();
    const input = document.getElementById("followupQuery");
    const query = input.value;
    input.value = "";
    input.style.height = "";
    fitSearchBox(input);
    return runSearch(query, []);
}

function appendTurn(query, drop) {
    const thread = document.getElementById("results");
    const id = ++turnCount;
    thread.insertAdjacentHTML("beforeend", `
        <section data-turn="${id}" class="turn">
            <h2 data-turn-heading tabindex="-1" class="turn-head"><span class="turn-label">You searched for</span><span class="turn-query">“${escapeHtml(query)}”</span></h2>
            <p class="turn-count" data-turn-count hidden></p>
            <div data-turn-body class="turn-body"></div>
        </section>`);
    while (thread.children.length > MAX_TURNS) thread.firstElementChild.remove();
    const turn = thread.lastElementChild;
    turn.dataset.q = query;
    turn.dataset.drop = drop.join(",");
    document.getElementById("followup").hidden = false;
    const page = document.querySelector(".results-page");
    if (page) page.classList.add("has-turns");   // the top box's example searches step aside (CSS); the follow-up box has its own
    fitSearchBox(document.getElementById("followupQuery"));
    return turn;
}

function clearThread() {
    document.getElementById("results").innerHTML = "";
    document.getElementById("followup").hidden = true;
    const page = document.querySelector(".results-page");
    if (page) page.classList.remove("has-turns");
}

// One polite sentence per search goes to the visually hidden status line; the results themselves are not a live region.
function setSearchStatus(text) {
    const el = document.getElementById("search-status");
    if (el) el.textContent = text;
}

function searchStatusText(data, ok, query) {
    if (!ok) return "The search didn't go through.";
    const n = (data.recommendations || []).length;
    if (!n) return `No cars found for ${query}.`;
    return `${n} ${n === 1 ? "car" : "cars"} found for ${query}.` + (data.relaxation ? " Nothing matched every requirement." : "");
}

// The staged copy while /predict runs, as [delay ms, text, announce?]. Pure so the schedule can be tested without timers.
// The last stage is for a cold start (Render sleeps after a quiet spell and can take up to a minute to wake); it is also
// written once to the polite status line, because the visible copy is aria-hidden.
const SLOW_WAIT_NOTE = "Still working. After a quiet spell the server can take up to a minute to wake up.";
function loadingStages(checking) {
    return [[2000, checking], [6000, "Ranking by reviews and owner feedback…"], [12000, SLOW_WAIT_NOTE, true]];
}

// three skeleton cards and staged copy while /predict runs (3-10 s); the shimmer is off under prefers-reduced-motion (CSS).
// The visible copy is aria-hidden: the status line above announces "Searching…" once instead of every stage.
function showSearchLoading(box, isCurrent = () => true) {
    const count = Number(((document.getElementById("results") || {}).dataset || {}).variantCount);
    const checking = count > 0 ? `Checking ${count.toLocaleString("en-IN")} variants…` : "Checking every current variant…";
    const card = `<div class="skeleton"><div class="skeleton-body"><div class="skeleton-line skeleton-line--title"></div><div class="skeleton-line"></div><div class="skeleton-line skeleton-line--short"></div></div></div>`;
    box.innerHTML = `<div class="loading-steps" aria-hidden="true"><p class="loading-status" data-loading-step>Reading your request…</p>${card.repeat(3)}</div>`;
    const label = box.querySelector("[data-loading-step]");
    const timers = loadingStages(checking)
        .map(([ms, text, announce]) => setTimeout(() => {
            if (!isCurrent()) return;   // the turn was cleared or a newer search started: leave the status line alone
            label.textContent = text;
            if (announce) setSearchStatus(text);
        }, ms));
    return () => timers.forEach(clearTimeout);
}

// each card name links to its own page (opens in a new tab, can be shared); the search is added once the turn is known
function linkCarTitles(box, query, drop) {
    box.querySelectorAll("article.car").forEach(card => {
        const a = card.querySelector(".car-title a");
        // the card's own variant, so the car page opens on the one the card showed (not the model's cheapest)
        const opts = { make: card.dataset.makeSlug, model: card.dataset.modelSlug, q: query, drop, variantId: Number(card.dataset.variantId) || null };
        if (a) a.href = detailUrl("/car", opts);
        const variants = card.querySelector("[data-variants-link]");   // the same page, opened at its variants section
        if (variants) variants.href = `${detailUrl("/car", opts)}#detail-variants`;
    });
}

// A calm, left-aligned panel (the look of the relaxation notice, not an alarm). opts.retry adds a "Try again" button that
// runSearch's click handler picks up through data-retry-search. The message is always our own copy, never server text.
function errorState(message, opts = {}) {
    const icon = ICONS.info.replace("<svg ", '<svg style="color:var(--accent-text)" ');
    const retry = opts.retry ? `<p><button type="button" class="btn btn-quiet" data-retry-search>Try again</button></p>` : "";
    return `<div class="state state--error" role="alert">${icon}<div><h3>${escapeHtml(opts.heading || "Couldn't load this")}</h3><p>${escapeHtml(message)}</p>${retry}</div></div>`;
}

// --- search failures: one fixed sentence per kind ---
const SEARCH_TIMEOUT_MS = 75000;      // total budget for one search, including the automatic retry
const SEARCH_RETRY_WAIT_MS = 3000;    // pause before the one automatic retry
const SEARCH_ERROR_COPY = {
    offline: "You seem to be offline. Check your connection, then try again.",
    waking: "The server is starting up. Try again in a few seconds.",
    timeout: "This is taking longer than it should.",
    server: "The search hit a problem on our side. Try again, or reword your search."
};

// Pure. `status` is the HTTP status (undefined when fetch itself threw), `json` is false when the body was not JSON
// (Render's own error page), `aborted` is our 75 s timer, `offline` is navigator.onLine === false.
// A fetch TypeError while online counts as "waking": on Render that is usually the cold start.
function searchErrorKind({ offline, aborted, status, json }) {
    if (offline) return "offline";
    if (aborted) return "timeout";
    if (status === undefined || status === 502 || status === 503 || status === 504 || json === false) return "waking";
    return "server";
}

function searchErrorState(kind) {
    return errorState(SEARCH_ERROR_COPY[kind] || SEARCH_ERROR_COPY.server, { heading: "Search didn't finish", retry: true });
}

// resolves after ms, or at once when the signal aborts
function abortableDelay(ms, signal) {
    return new Promise(resolve => {
        const t = setTimeout(done, ms);
        function done() { clearTimeout(t); signal.removeEventListener("abort", done); resolve(); }
        signal.addEventListener("abort", done);
    });
}

// one POST to /predict -> { data } on success, or { kind } for searchErrorKind's answer
async function attemptSearch(query, drop, signal) {
    let response;
    try {
        response = await fetch("/predict", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(drop.length ? { query, drop } : { query }),
            signal
        });
    } catch (error) {
        return { kind: searchErrorKind({ offline: navigator.onLine === false, aborted: signal.aborted, status: undefined }) };
    }
    let data = null, json = true;
    try { data = await response.json(); } catch (error) { json = false; }
    if (signal.aborted) return { kind: "timeout" };
    if (response.ok && json) return { data };
    return { kind: searchErrorKind({ offline: navigator.onLine === false, aborted: false, status: response.status, json }) };
}

// The whole request: one 75 s budget covers the search and its single automatic retry; the budget timer is cleared on every exit.
// Resolves to { data } or { kind }.
async function requestSearch(query, drop) {
    const controller = new AbortController();
    const budget = setTimeout(() => controller.abort(), SEARCH_TIMEOUT_MS);
    try {
        let outcome = await attemptSearch(query, drop, controller.signal);
        if (outcome.kind === "waking" && !controller.signal.aborted) {
            // a 502/503/504 or Render's own page usually means the service is still waking: wait, then ask once more
            await abortableDelay(SEARCH_RETRY_WAIT_MS, controller.signal);
            outcome = controller.signal.aborted ? { kind: "timeout" } : await attemptSearch(query, drop, controller.signal);
        }
        return outcome;
    } finally {
        clearTimeout(budget);
    }
}

// --- keeping the results across Back, forward and "Back to search" ---
// Each good /predict answer is kept in sessionStorage for 30 minutes (12 answers at most), keyed by the catalogue's data date,
// the query and the dropped constraints. The thread (every turn's query, drops and sort) and the view (scroll, open panels, open
// reviews and reasons, the example chips) live in history.state. Back then draws the answers at once: no skeleton, no request.
// Every storage call is in try/catch; without storage the page searches again, as it always did.
const RESULT_CACHE_KEY = "carrec.results";
const RESULT_CACHE_TTL = 30 * 60 * 1000;
const RESULT_CACHE_MAX = 12;

function catalogueStamp() {
    const main = document.querySelector("[data-catalogue]");
    return main ? main.dataset.catalogue || "" : "";
}

// "<data date>|<kb run>" is part of the key, so a catalogue update never shows an old answer
function resultCacheKey(query, drop) {
    return JSON.stringify([catalogueStamp(), query, drop]);
}

function readResultCache() {
    try {
        const list = JSON.parse(sessionStorage.getItem(RESULT_CACHE_KEY) || "[]");
        if (!Array.isArray(list)) return [];
        const now = Date.now();
        return list.filter(e => e && typeof e.k === "string" && typeof e.t === "number" && e.d && typeof e.d === "object"
            && now - e.t < RESULT_CACHE_TTL && e.t <= now + 60000);
    } catch (error) { return []; }
}

function writeResultCache(list) {
    let keep = list.slice(-RESULT_CACHE_MAX);
    while (keep.length) {
        try { sessionStorage.setItem(RESULT_CACHE_KEY, JSON.stringify(keep)); return; }
        catch (error) { keep = keep.slice(1); }   // full or blocked: drop the oldest and try again
    }
    try { sessionStorage.removeItem(RESULT_CACHE_KEY); } catch (error) { /* nothing to keep it in */ }
}

function cacheGet(query, drop) {
    if (!catalogueStamp()) return null;
    const key = resultCacheKey(query, drop);
    const hit = readResultCache().find(e => e.k === key);
    return hit ? hit.d : null;
}

function cachePut(query, drop, data) {
    if (!catalogueStamp() || !data || typeof data !== "object") return;
    const key = resultCacheKey(query, drop);
    writeResultCache(readResultCache().filter(e => e.k !== key).concat({ k: key, t: Date.now(), d: data }));
}

function navigationType() {
    try { const e = performance.getEntriesByType("navigation")[0]; return e ? e.type : ""; } catch (error) { return ""; }
}

// the car page's and the compare page's "Back to search" links are plain links to /recommend?q=...
function cameFromCarOrCompare() {
    try {
        const ref = new URL(document.referrer);
        return ref.origin === location.origin && /^\/(car|compare)(\/|$)/.test(ref.pathname);
    } catch (error) { return false; }
}

function turnSort(turn) {
    const cards = turn.querySelector(".cards");
    const key = cards ? cards.dataset.sort : "";
    return SORT_KEYS.includes(key) && key !== "best" ? key : "";
}

function threadSnapshot() {
    return [...document.querySelectorAll("[data-turn]")].map(t => ({
        id: Number(t.dataset.turn) || 0, q: t.dataset.q || "", drop: t.dataset.drop ? t.dataset.drop.split(",") : [], sort: turnSort(t)
    }));
}

// the thread as history.state kept it, or null when it is missing or not shaped like one
function validThread(thread) {
    if (!Array.isArray(thread) || !thread.length || thread.length > MAX_TURNS) return null;
    const out = [];
    for (const t of thread) {
        if (!t || typeof t.q !== "string" || !t.q.trim() || !Array.isArray(t.drop) || !t.drop.every(d => typeof d === "string")) return null;
        out.push({ id: Number(t.id) > 0 ? Number(t.id) : out.length + 1, q: t.q, drop: t.drop, sort: SORT_KEYS.includes(t.sort) ? t.sort : "" });
    }
    return out;
}

function viewSnapshot() {
    const turns = [...document.querySelectorAll("[data-turn]")];
    const view = { y: Math.round(window.scrollY), panels: [], reviews: [], reasons: [], chips: [] };
    turns.forEach((turn, t) => {
        turn.querySelectorAll("article.car").forEach(card => {
            const v = card.dataset.variantId;
            if (!v) return;
            const next = card.nextElementSibling;
            if (next && next.matches(".detail")) view.panels.push([t, v]);
            if (card.dataset.reviews === "expanded") view.reviews.push([t, v]);
            if (card.querySelector("[data-reasons-toggle][aria-expanded=true]")) view.reasons.push([t, v]);
        });
    });
    view.chips = [...document.querySelectorAll("[data-suggestions]")].map(box => [...box.querySelectorAll("[data-suggestion]")].map(b => b.dataset.suggestion));
    return view;
}

// writes the thread (and, when `withView`, the view) into the current history entry; the URL does not change
function saveThreadState(withView) {
    try {
        if (!document.querySelector("[data-turn]")) return;
        const state = Object.assign({}, window.history.state, { thread: threadSnapshot() });
        if (withView) state.view = viewSnapshot();
        window.history.replaceState(state, "");
    } catch (error) { /* the page still works; Back just searches again */ }
}

let userMovedPage = false;

// opens what was open and scrolls back. Panels load their detail from /api/car, so the position is set once at once and again
// when the last of them has loaded, unless the person has scrolled meanwhile.
function restoreView(view) {
    if (!view || typeof view !== "object") return;
    const turns = [...document.querySelectorAll("[data-turn]")];
    const cardOf = pair => {
        const turn = Array.isArray(pair) && turns[pair[0]];
        return turn ? turn.querySelector(`article.car[data-variant-id="${CSS.escape(String(pair[1]))}"]`) : null;
    };
    const each = (list, fn) => (Array.isArray(list) ? list : []).forEach(pair => { const card = cardOf(pair); if (card) fn(card); });
    each(view.reviews, card => { const b = card.querySelector("[data-reviews-toggle]"); if (b && b.getAttribute("aria-expanded") !== "true") toggleReviews(b); });
    each(view.reasons, card => { const b = card.querySelector("[data-reasons-toggle]"); if (b && b.getAttribute("aria-expanded") !== "true") toggleReasons(b); });
    const panels = [];
    each(view.panels, card => {
        const b = card.querySelector("[data-detail]");
        if (!b) return;
        toggleDetail(b);
        const panel = card.nextElementSibling;
        if (panel && panel.matches(".detail")) {
            panel.style.transition = "none";   // already open, as it was: no slide that would move the page under the saved position
            panel.classList.add("open");
            requestAnimationFrame(() => { panel.style.transition = ""; });
            panels.push(panel);
        }
    });
    const y = Number(view.y) || 0;
    userMovedPage = false;
    const back = () => { if (!userMovedPage) window.scrollTo({ top: y, left: 0, behavior: "instant" }); };
    requestAnimationFrame(back);
    if (!panels.length) return;
    const started = Date.now();
    const wait = () => {
        const busy = panels.some(p => p.isConnected && p.querySelector(".detail-body[aria-busy]"));
        if (busy && Date.now() - started < 8000) setTimeout(wait, 60);
        else requestAnimationFrame(back);
    };
    setTimeout(wait, 60);
}

// every turn of a saved thread, each from the cache when `useCache` (a turn not in the cache is fetched as usual), then the view
async function restoreThread(thread, view, useCache) {
    const saved = turnCount;
    for (const t of thread) {
        turnCount = t.id - 1;   // the same turn numbers as before, so older history entries still find their turns
        await runSearch(t.q, t.drop, false, t.sort, { cache: useCache, restore: true });
    }
    turnCount = Math.max(saved, turnCount);
    restoreView(view);
    saveThreadState(false);
}

function initBackCache() {
    const mark = () => { userMovedPage = true; };
    ["wheel", "touchstart", "keydown", "pointerdown"].forEach(type => window.addEventListener(type, mark, { passive: true }));
    window.addEventListener("pagehide", () => saveThreadState(true));
    // a car link, "Full details" and the compare link leave the page: keep the view first
    document.addEventListener("click", e => {
        if (e.target.closest && e.target.closest(".results-page a[href^='/car/'], .results-page a[href^='/compare']")) saveThreadState(true);
    }, true);
    // the page came back from the back/forward cache with its DOM as it was; only the compare selection may have changed meanwhile
    window.addEventListener("pageshow", e => { if (e.persisted) refreshCompare(); });
}

// push: add a history entry (a new search) or replace the current one (page load, back/forward)
// opts.cache: draw a saved answer at once when there is one; opts.restore: part of a thread coming back (no history change, no scrolling)
async function runSearch(query, drop = [], push = true, sort = "", opts = {}) {
    if (!query.trim()) return;

    // opts.turn: "Try again" reruns inside the turn that failed (same query, drops and sort), so no new turn and no history entry
    const seq = ++searchSeq;   // the latest search owns the status line
    const turn = opts.turn || appendTurn(query, drop);
    turn.dataset.sortKey = sort;
    const url = searchUrl(query, drop, sort);
    if (!opts.restore && !opts.turn) {
        const state = { q: query, drop, turn: turn.dataset.turn };
        if (push && url !== location.pathname + location.search) window.history.pushState(state, "", url);
        else window.history.replaceState(state, "", url);
    }
    // the first turn sits right under the top box; later turns are scrolled into view, again once
    // their results are in (the page may be too short to bring the heading up before that)
    const scroll = Boolean(turn.previousElementSibling) && !opts.restore && !opts.turn;
    // on a phone the first search also brings its heading up under the header once the results are in, unless the user scrolled meanwhile
    const phone = window.matchMedia("(max-width: 767px)").matches;
    const startY = window.scrollY;

    const box = turn.querySelector("[data-turn-body]");
    const show = (data, ok) => {
        renderResults(box, data, ok, location.origin + url);
        linkCarTitles(box, query, drop);
        if (ok) requestExplanations(box, data, query, drop, opts.restore);
        if (sort && sort !== "best") applySort(turn, sort);
        syncCompareButtons(box);
        if (!turn.nextElementSibling) {   // a retry on an older turn leaves the tray alone: it follows the latest search
            trayPref = "";
            renderCompareTray();
        }   // the tray's link follows the latest search, and it folds to a pill when none of its cars is in these results
        setSearchStatus(searchStatusText(data, ok, query));
        if (opts.restore) return;
        if (scroll) {
            scrollToTurn(turn);
            turn.querySelector("[data-turn-heading]").focus({ preventScroll: true });  // later searches: keyboard and screen-reader users land on the new results
        } else if (phone && ok && Math.abs(window.scrollY - startY) < 8) {
            scrollToTurn(turn);
        }
    };

    const saved = opts.cache ? cacheGet(query, drop) : null;
    if (saved) {   // Back, forward, "Back to search": the answer is already here
        show(saved, true);
        saveThreadState(false);
        return;
    }

    setSearchStatus("Searching…");
    const stopLoading = showSearchLoading(box, () => turn.isConnected && seq === searchSeq);
    if (scroll) scrollToTurn(turn);

    let outcome;
    try {
        outcome = await requestSearch(query, drop);
    } finally {
        stopLoading();
    }
    if (!turn.isConnected) return;  // thread was cleared meanwhile
    if (outcome.kind) {
        box.innerHTML = searchErrorState(outcome.kind);
        setSearchStatus(SEARCH_ERROR_COPY[outcome.kind]);
    } else {
        try {
            show(outcome.data, true);
            cachePut(query, drop, outcome.data);
        } catch (error) {
            // drawing the answer threw: say so in the panel instead of leaving a half-drawn box
            console.error(error);
            box.innerHTML = searchErrorState("server");
            setSearchStatus(SEARCH_ERROR_COPY.server);
        }
    }
    saveThreadState(false);
}

function renderResults(box, data, ok, link) {
    box.innerHTML = "";

    if (!ok) {
        box.innerHTML = searchErrorState("server");   // never the server's own text
        return;
    }

    const banner = buildUnsupportedBanner(data);

    if (data.message && (!data.recommendations || !data.recommendations.length)) {
        const hints = buildRelaxationHints(data.relaxation_hints);
        box.innerHTML = banner + buildResultsToolbar(data, link) + `<div class="state">
            <h3>${escapeHtml(data.message)}</h3>
            <p>${hints ? "Loosen one requirement to see close matches:" : "Try a wider budget or fewer must-haves."}</p>
            ${hints}
        </div>`;
        return;
    }

    if (data.engine === "v3" && (data.recommendations || []).length) {
        renderV3Results(box, data, banner, link);
        return;
    }

    const recs = data.recommendations || [];
    const topScore = recs.length ? Math.max(...recs.map(r => Number(r.ranking_score) || 0)) : 0;
    box.innerHTML = banner + buildResultsToolbar(data, link)
        + `<div class="cards">${recs.map((car, i) => buildCarCard(car, i, recs, topScore, data.intent)).join("")}</div>`;
}

async function copyLink(button) {
    try {
        await navigator.clipboard.writeText(button.dataset.copyLink);
        button.textContent = "Link copied";
    } catch (error) {
        window.prompt("Copy this link:", button.dataset.copyLink);
    }
    setTimeout(() => { button.textContent = "Copy link"; }, 2000);
}

// --- suggestion chips ---
const SUGGESTION_COUNT = 5;
const SUGGESTION_MIN_CATEGORIES = 3;
const SUGGESTION_MOBILE_MAX_CHARS = 28;

function shuffled(items) {
    const out = [...items];
    for (let i = out.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [out[i], out[j]] = [out[j], out[i]];
    }
    return out;
}

// `count` random queries from at least SUGGESTION_MIN_CATEGORIES categories (fewer if count is smaller),
// avoiding the set on screen where possible
function pickSuggestions(all, previous = [], count = SUGGESTION_COUNT) {
    const fresh = all.filter(s => !previous.includes(s.query));
    const pool = shuffled(fresh.length >= count ? fresh : all);
    const minCategories = Math.min(SUGGESTION_MIN_CATEGORIES, count);
    const picked = [];
    for (const s of pool) {  // one per category first
        if (picked.length < minCategories && !picked.some(p => p.category === s.category)) picked.push(s);
    }
    for (const s of pool) {
        if (picked.length < count && !picked.includes(s)) picked.push(s);
    }
    return shuffled(picked);
}

// a saved chip set if it is a short list of strings, else null (the chips are picked at random)
function chipSet(list, count) {
    return Array.isArray(list) && list.length && list.length <= count && list.every(q => typeof q === "string" && q) ? list : null;
}

// box: the <div data-suggestions> under a query input; onPick(query) runs the search
async function initSuggestions(box, onPick, count = SUGGESTION_COUNT, initial = null) {
    let all;
    try {
        all = await (await fetch("/static/suggested_queries.json")).json();
    } catch (error) {
        return;  // suggestions are optional
    }
    // on a phone the chips are one swipeable row and long ones are cut off: prefer the short ideas (up to 28 characters)
    const phone = window.matchMedia("(max-width: 599px)").matches;
    const short = all.filter(s => s.query.length <= SUGGESTION_MOBILE_MAX_CHARS);
    if (phone && short.length >= count) all = short;
    let shown = [];
    const render = () => {
        const kept = initial;   // the set this search showed before Back: shown again once
        initial = null;
        shown = kept ? kept : pickSuggestions(all, shown, count).map(s => s.query);
        box.innerHTML = shown.map(q => `<button type="button" data-suggestion="${escapeHtml(q)}" title="${escapeHtml(q)}" class="chip-btn">${escapeHtml(q)}</button>`).join("")
            + `<button type="button" data-more-ideas class="chip-btn chip-more">Show more ideas ↻</button>`;
    };
    render();

    box.addEventListener("click", e => {
        const chipButton = e.target.closest("[data-suggestion]");
        if (chipButton) {
            chipButton.blur();  // the search has started; don't keep rotation paused on focus
            onPick(chipButton.dataset.suggestion);
        }
        else if (e.target.closest("[data-more-ideas]")) render();
    });

    // no auto-rotation: chips only change when the user presses "More ideas" (WCAG 2.2.2)
}

// --- homepage hero mosaic (brochure thumbnails from static/hero_images.json) ---
const HERO_TILES = 24;  // CSS shows 24 / 16 / 12 by viewport; hidden tiles are lazy and never load

async function initHeroMosaic(box) {
    let images;
    try {
        images = await (await fetch("/static/hero_images.json")).json();
    } catch (error) {
        return;  // the hero reads fine on its plain dark background
    }
    box.innerHTML = shuffled(images).slice(0, HERO_TILES)
        .map(img => `<img src="${escapeHtml(img.src)}" alt="${escapeHtml(img.alt)}" width="400" height="300" loading="lazy" decoding="async">`)
        .join("");
}

function initNewCarPage() {
    const thread = document.getElementById("results");
    window.history.scrollRestoration = "manual";  // back/forward scroll to the turn themselves
    thread.addEventListener("click", e => {
        const hint = e.target.closest("[data-drop-key]");
        if (hint) {
            const turn = hint.closest("[data-turn]");
            const drop = turn.dataset.drop ? turn.dataset.drop.split(",") : [];
            runSearch(turn.dataset.q, [...drop, hint.dataset.dropKey]);
        }
        const retry = e.target.closest("[data-retry-search]");
        if (retry) {
            const turn = retry.closest("[data-turn]");
            runSearch(turn.dataset.q, turn.dataset.drop ? turn.dataset.drop.split(",") : [], false, turn.dataset.sortKey || "", { turn });
            turn.querySelector("[data-turn-heading]").focus({ preventScroll: true });   // the button is gone once loading shows
        }
        const refine = e.target.closest("[data-refine]");
        if (refine) {
            const turn = refine.closest("[data-turn]");
            runSearch(`${turn.dataset.q} ${refine.dataset.refine}`, turn.dataset.drop ? turn.dataset.drop.split(",") : []);
        }
        const copy = e.target.closest("[data-copy-link]");
        if (copy) copyLink(copy);
        const details = e.target.closest("[data-detail]");
        if (details) toggleDetail(details);
        const reviews = e.target.closest("[data-reviews-toggle]");
        if (reviews) toggleReviews(reviews);
        const reasonsBtn = e.target.closest("[data-reasons-toggle]");
        if (reasonsBtn) toggleReasons(reasonsBtn);
        const cite = e.target.closest("[data-cite]");
        if (cite) { e.preventDefault(); followCite(cite); }
        const compare = e.target.closest("[data-compare]");
        if (compare) onCompareButton(compare);
    });
    thread.addEventListener("change", e => {
        const control = e.target.closest("input[data-sort-key], select[data-sort-select]");
        if (control) applySort(control.closest("[data-turn]"), control.value);
    });
    refreshCompare();
    window.addEventListener("resize", () => syncTrayPadding(document.getElementById("compare-tray")));

    // the chips the person saw come back as they were (history.state keeps them with the view)
    const nav = navigationType();
    const state = window.history.state;
    const restoring = (nav === "back_forward" || nav === "reload") && state && validThread(state.thread);
    const savedChips = restoring && state.view && Array.isArray(state.view.chips) ? state.view.chips : [];
    document.querySelectorAll("[data-suggestions]").forEach((box, i) => {
        const input = box.closest("form").querySelector("input, textarea");
        initSuggestions(box, q => {
            input.value = q;
            fitSearchBox(input);
            runSearch(q, []);
            if (input.id === "followupQuery") { input.value = ""; input.style.height = ""; fitSearchBox(input); }
        }, Number(box.dataset.count) || SUGGESTION_COUNT, chipSet(savedChips[i], Number(box.dataset.count) || SUGGESTION_COUNT));
    });

    document.querySelector("[data-new-search]").addEventListener("click", () => {
        clearThread();
        const input = document.getElementById("userQuery");
        input.value = "";
        input.style.height = "";
        fitSearchBox(input);
        window.history.pushState({}, "", location.pathname);
        window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? "auto" : "smooth" });
        input.focus();
    });

    // back/forward: scroll to that search's turn if it is still in the thread, else bring the saved thread back (from the saved answers)
    window.addEventListener("popstate", e => {
        const { q, drop, sort } = searchFromUrl();
        const turn = e.state && e.state.turn && thread.querySelector(`[data-turn="${e.state.turn}"]`);
        document.getElementById("userQuery").value = q;
        fitSearchBox(document.getElementById("userQuery"));
        if (turn) {
            scrollToTurn(turn);
            return;
        }
        clearThread();
        const saved = e.state && validThread(e.state.thread);
        if (saved) restoreThread(saved, e.state.view, true);
        else if (q) runSearch(q, drop, false, sort, { cache: true });
    });
    initBackCache();

    const fromUrl = searchFromUrl();
    let saved = null;
    try {
        saved = localStorage.getItem("userQuery");  // handed over by older landing-page links
        if (saved) localStorage.removeItem("userQuery");
    } catch (error) { /* storage blocked: nothing was handed over */ }
    const first = fromUrl.q ? fromUrl : (saved ? { q: saved, drop: [] } : null);
    if (first) {
        document.getElementById("userQuery").value = first.q;
        fitSearchBox(document.getElementById("userQuery"));
        // Back/forward and a link back from a car or compare page draw saved answers; a reload or a typed address searches again
        const useCache = nav === "back_forward" || (nav === "navigate" && cameFromCarOrCompare());
        if (restoring) restoreThread(validThread(state.thread), state.view, useCache);
        else runSearch(first.q, first.drop, false, first.sort, { cache: useCache });
    }
}


// 🚗 USED CARS HANDLER
async function sendUsedQuery(event) {
    if (event) event.preventDefault();
    const queryInput = document.getElementById("usedQuery").value;
    const resultsBox = document.getElementById("results");

    if (!queryInput.trim()) return;

    resultsBox.innerHTML = `
        <div class="w-full h-64 flex flex-col items-center justify-center border border-dashed border-base-800 rounded-2xl">
            <div class="w-8 h-8 rounded-full border-2 border-cyan-500/20 border-t-cyan-500 animate-spin mb-4"></div>
            <p class="font-mono text-cyan-500 text-sm animate-pulse">Running Scrapers...</p>
        </div>
    `;

    try {
        const response = await fetch("/used-cars", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query: queryInput })
        });
        
        const data = await response.json();
        resultsBox.innerHTML = "";

        if (!response.ok) {
            resultsBox.innerHTML = `<div class="p-4 border border-danger-900 bg-danger-900/10 text-danger-400 rounded-xl font-mono text-sm">Error: ${data.error || "Request failed"}</div>`;
            return;
        }

        // Render Source Errors
        if (data.source_errors && data.source_errors.length > 0) {
            const errorBlock = document.createElement("div");
            errorBlock.className = "w-full mb-6 p-5 border border-danger-900/50 bg-danger-900/10 rounded-2xl";
            errorBlock.innerHTML = `
                <p class="font-mono text-xs text-danger-400 tracking-widest uppercase mb-3">Scraping Warnings</p>
                <div class="flex flex-col gap-2">
                    ${data.source_errors.map(err => `
                        <div class="flex items-center gap-3 text-sm text-danger-200 bg-danger-900/20 p-3 rounded-lg border border-danger-900/30">
                            <span class="px-2 py-1 bg-danger-900/50 text-danger-300 font-mono text-[10px] rounded">${err.source}</span>
                            <span class="truncate">${err.error}</span>
                        </div>
                    `).join('')}
                </div>
            `;
            resultsBox.appendChild(errorBlock);
        }

        if (!data.recommendations || !data.recommendations.length) {
            resultsBox.innerHTML += `<div class="p-6 border border-base-800 bg-base-900 rounded-xl text-center"><p class="font-display text-xl text-base-200">No used cars found for this query.</p></div>`;
            return;
        }

        const grid = document.createElement("div");
        grid.className = "grid grid-cols-1 md:grid-cols-2 gap-5";
        
        data.recommendations.forEach(car => {
            const price = car.price || "N/A";
            const location = car.location || "N/A";
            const source = car.source || "Unknown";
            const image = car.image_url || "/static/pic.avif";
            
            grid.innerHTML += `
                <a href="${car.listing_url || '#'}" target="_blank" class="flex flex-col bg-base-900 border border-base-800 rounded-[20px] overflow-hidden group hover:border-cyan-500/50 transition-colors">
                    <div class="relative h-48 w-full overflow-hidden border-b border-base-800">
                        <img src="${image}" class="absolute inset-0 w-full h-full object-cover transition-transform duration-700 group-hover:scale-105">
                        <div class="absolute top-3 left-3 px-2 py-1 bg-base-950/80 backdrop-blur border border-base-700 rounded text-cyan-400 font-mono text-[10px] tracking-widest uppercase shadow-lg">
                            ${source}
                        </div>
                    </div>
                    <div class="p-5 flex flex-col flex-1">
                        <h3 class="font-display text-xl font-bold text-white mb-3 line-clamp-2 leading-tight">${car.title}</h3>
                        <div class="mt-auto grid grid-cols-2 gap-3">
                            <div class="bg-base-950 rounded-lg p-2.5 border border-base-800">
                                <p class="font-mono text-[9px] text-base-400 uppercase mb-0.5">Price</p>
                                <p class="font-sans font-medium text-white text-sm truncate">${price}</p>
                            </div>
                            <div class="bg-base-950 rounded-lg p-2.5 border border-base-800">
                                <p class="font-mono text-[9px] text-base-400 uppercase mb-0.5">Location</p>
                                <p class="font-sans font-medium text-white text-sm truncate">${location}</p>
                            </div>
                        </div>
                    </div>
                </a>
            `;
        });
        
        resultsBox.appendChild(grid);

    } catch (error) {
        resultsBox.innerHTML = `<div class="p-4 border border-danger-900 bg-danger-900/10 text-danger-400 rounded-xl font-mono text-sm">Frontend Error: ${error.message}</div>`;
    }
}

// --- search box: a textarea that grows to two lines, so a long query stays visible while typing; Enter still searches ---
// fits the box to its text, up to the two lines the CSS allows. A box inside a hidden form has no height to measure
// (the follow-up form starts hidden): sizing it then would set 0px and its one line would overflow, so it waits until shown.
function fitSearchBox(box) {
    if (!box || typeof box.getClientRects !== "function" || !box.getClientRects().length) return;
    box.style.height = "auto";
    box.style.height = box.scrollHeight + "px";
}

function initSearchBoxes() {
    document.querySelectorAll(".search textarea").forEach(box => {
        const fit = () => fitSearchBox(box);
        box.addEventListener("input", fit);
        box.addEventListener("keydown", e => {
            if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
                e.preventDefault();
                if (box.form) box.form.requestSubmit();
            }
        });
        fit();
    });
}

// --- compare page on a phone: which cars are in view ("Cars 1–2 of 4") and a fade at the right edge while more columns wait ---
function initComparePage() {
    const frame = document.querySelector("[data-compare-frame]");
    const scroller = frame && frame.querySelector(".compare-scroll");
    if (!scroller) return;
    const label = document.querySelector("[data-compare-range]");
    const cols = [...scroller.querySelectorAll("thead th[scope=col]")];
    const update = () => {
        const wide = scroller.scrollWidth > scroller.clientWidth + 2;
        frame.classList.toggle("has-more", wide && scroller.scrollLeft + scroller.clientWidth < scroller.scrollWidth - 2);
        if (!label) return;
        label.hidden = !wide;
        if (!wide) return;
        const box = scroller.getBoundingClientRect();
        const corner = scroller.querySelector(".compare-corner");
        const from = box.left + (corner ? corner.getBoundingClientRect().width : 0);
        // a car counts as in view when at least half of its column is beside the label column
        const seen = cols.map((c, i) => [i + 1, c.getBoundingClientRect()])
            .filter(([, r]) => Math.min(r.right, box.right) - Math.max(r.left, from) >= r.width / 2).map(([n]) => n);
        if (!seen.length) return;
        const first = seen[0], last = seen[seen.length - 1];
        label.textContent = first === last ? `Car ${first} of ${cols.length}` : `Cars ${first}–${last} of ${cols.length}`;
    };
    scroller.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
}

// --- theme: one control on every page. auto follows the OS; light and dark are set on <html data-theme>.
// The saved choice is applied before first paint by templates/_theme_head.html; this wires the button.
const THEME_KEY = "carrec-theme";
const THEME_MODES = ["auto", "light", "dark"];

function initTheme() {
    const btn = document.getElementById("themebtn");
    let mode = "auto";
    try {
        const saved = localStorage.getItem(THEME_KEY);
        if (THEME_MODES.includes(saved)) mode = saved;
    } catch (e) { /* storage unavailable: stay on auto */ }
    const apply = () => {
        const root = document.documentElement;
        if (mode === "auto") root.removeAttribute("data-theme");
        else root.setAttribute("data-theme", mode);
        const label = btn && btn.querySelector("[data-theme-label]");
        if (label) label.textContent = mode.charAt(0).toUpperCase() + mode.slice(1);
        if (btn) btn.setAttribute("aria-label", `Theme: ${mode.charAt(0).toUpperCase() + mode.slice(1)}`);   // the icon-only button on phones
    };
    apply();
    if (!btn) return;
    btn.addEventListener("click", () => {
        mode = THEME_MODES[(THEME_MODES.indexOf(mode) + 1) % THEME_MODES.length];
        apply();
        try { localStorage.setItem(THEME_KEY, mode); } catch (e) { /* not saved */ }
    });
}

// phones: the main links sit behind a menu button; Escape or a tap outside closes it and Escape returns focus to the button
function initNavMenu() {
    const header = document.querySelector(".site-header"), toggle = document.querySelector(".nav-toggle");
    if (!header || !toggle) return;
    const set = open => {
        header.toggleAttribute("data-nav-open", open);
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
    };
    toggle.addEventListener("click", () => set(!header.hasAttribute("data-nav-open")));
    document.addEventListener("keydown", e => {
        if (e.key === "Escape" && header.hasAttribute("data-nav-open")) { set(false); toggle.focus(); }
    });
    document.addEventListener("click", e => { if (header.hasAttribute("data-nav-open") && !header.contains(e.target)) set(false); });
    // a tap on a link inside the menu (an in-page one like /#how-it-works too) closes it; so does Tab or a tap moving focus out of the header
    const nav = document.getElementById("site-nav");
    if (nav) nav.addEventListener("click", e => { if (e.target.closest("a")) set(false); });
    header.addEventListener("focusout", e => { if (header.hasAttribute("data-nav-open") && e.relatedTarget && !header.contains(e.relatedTarget)) set(false); });
}

if (typeof document !== "undefined") {
    document.addEventListener("DOMContentLoaded", initNavMenu);
    document.addEventListener("DOMContentLoaded", initSearchBoxes);
    document.addEventListener("DOMContentLoaded", initTheme);
    document.addEventListener("DOMContentLoaded", initComparePage);
}

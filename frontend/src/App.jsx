import { useEffect, useId, useRef, useState } from 'react';

const STATUS_BADGE = {
  'Meets': 'badge badge-ok',
  'Meets all screened requirements': 'badge badge-ok',
  'Low': 'badge badge-ok',
  'Insufficient data': 'badge badge-warn',
  'Medium': 'badge badge-warn',
  'Does not meet': 'badge badge-bad',
  'Does not meet all requirements': 'badge badge-bad',
  'High': 'badge badge-bad',
};

const EMPTY_FORM = {
  furnace_type: '',
  temperature_c: '',
  slag_chemistry: '',
  atmosphere: '',
  thermal_cycling: '',
  use_max_density: false,
  max_density_g_cm3: '',
  use_min_ccs: false,
  min_ccs_mpa: '',
  use_min_shock: false,
  min_thermal_shock_cycles: '',
  require_electrical_insulation: false,
  top_materials: 4,
};

const COMPARISON_BAR_METRICS = [
  { key: 'max_service_c', label: 'Max Service Temp', unit: '°C', ceiling: 2000 },
  { key: 'ccs_mpa', label: 'CCS (Cold Crushing Strength)', unit: 'MPa', ceiling: 180 },
  { key: 'thermal_shock_cycles', label: 'Thermal Shock Cycles', unit: 'cycles', ceiling: 110 },
  { key: 'k_1000_w_mk', label: 'Thermal Conductivity (k)', unit: 'W/m·K', ceiling: 30 },
  { key: 'bulk_density_g_cm3', label: 'Bulk Density', unit: 'g/cm³', ceiling: 6 },
];

function buildPayload(form) {
  return {
    furnace_type: form.furnace_type || 'General Industrial Furnace',
    temperature_c: Number(form.temperature_c || 1400),
    slag_chemistry: form.slag_chemistry || 'neutral',
    atmosphere: form.atmosphere || 'oxidising',
    thermal_cycling: form.thermal_cycling || 'moderate',
    max_density_g_cm3:
      form.use_max_density && form.max_density_g_cm3 !== '' ? Number(form.max_density_g_cm3) : null,
    min_ccs_mpa: form.use_min_ccs && form.min_ccs_mpa !== '' ? Number(form.min_ccs_mpa) : null,
    min_thermal_shock_cycles:
      form.use_min_shock && form.min_thermal_shock_cycles !== ''
        ? Number(form.min_thermal_shock_cycles)
        : null,
    max_slag_index: null,
    require_electrical_insulation: Boolean(form.require_electrical_insulation),
    top_materials: Number(form.top_materials),
  };
}

export default function App() {
  const formHeadingId = useId();
  const compareTitleId = useId();
  const compareCaptionId = useId();
  const compareDialogRef = useRef(null);
  const pointerOutsideRef = useRef(false);

  const [metadata, setMetadata] = useState(null);
  const [catalog, setCatalog] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);
  const [hasSubmittedRequirements, setHasSubmittedRequirements] = useState(false);
  const [recommendation, setRecommendation] = useState(null);
  const [draftCompareIds, setDraftCompareIds] = useState([]);
  const [comparison, setComparison] = useState(null);
  const [useLlmAgent, setUseLlmAgent] = useState(false);
  const [catalogSearch, setCatalogSearch] = useState('');
  const [loadingRec, setLoadingRec] = useState(false);
  const [loadingCompare, setLoadingCompare] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [statusAnnouncement, setStatusAnnouncement] = useState('');

  useEffect(() => {
    async function bootstrap() {
      try {
        const [metaRes, catRes] = await Promise.all([
          fetch('/api/metadata'),
          fetch('/api/catalog'),
        ]);
        if (!metaRes.ok || !catRes.ok) {
          throw new Error('Failed to load catalog metadata from RefracIQ API.');
        }
        const metaJson = await metaRes.json();
        const catJson = await catRes.json();
        setMetadata(metaJson);
        setCatalog(catJson.items || []);
      } catch (err) {
        setErrorMsg(err.message || 'Backend connection failed. Start FastAPI on port 8000.');
      }
    }
    bootstrap();
  }, []);

  async function runRecommendation(e) {
    e.preventDefault();
    if (
      !form.furnace_type ||
      form.temperature_c === '' ||
      !form.slag_chemistry ||
      !form.atmosphere ||
      !form.thermal_cycling
    ) {
      setErrorMsg(
        'Please select an operating environment, temperature, slag chemistry, atmosphere, and thermal cycling level.'
      );
      return;
    }

    setLoadingRec(true);
    setErrorMsg('');
    try {
      const res = await fetch('/api/recommend', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildPayload(form)),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || 'Recommendation request failed.');
      }
      const data = await res.json();
      setHasSubmittedRequirements(true);
      setRecommendation(data);
      // Do NOT auto-select materials for comparison; leave choice to the user
      setStatusAnnouncement(
        `Found ${data.recommended_materials?.length || 0} candidate materials across ${data.top_families?.length || 0} refractory families.`
      );
    } catch (err) {
      setErrorMsg(err.message || 'Failed to compute recommendations.');
    } finally {
      setLoadingRec(false);
    }
  }

  async function runComparison(idsToCompare, withLlm = useLlmAgent) {
    if (idsToCompare.length < 2) {
      setErrorMsg('Please select at least 2 materials to compare.');
      return;
    }
    setLoadingCompare(true);
    setErrorMsg('');
    try {
      const reqPayload = hasSubmittedRequirements ? buildPayload(form) : null;
      const res = await fetch('/api/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          material_ids: idsToCompare,
          requirements: reqPayload,
          use_llm_agent: withLlm,
        }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || 'Comparison request failed.');
      }
      const data = await res.json();
      setComparison(data);
      setStatusAnnouncement(`Compared ${data.material_ids.length} materials side by side.`);
      if (compareDialogRef.current?.open) {
        compareDialogRef.current.close('compared');
      }
    } catch (err) {
      setErrorMsg(err.message || 'Comparison failed.');
    } finally {
      setLoadingCompare(false);
    }
  }

  async function handleDownloadPdf() {
    const ids = comparison?.material_ids || [];
    if (!ids.length) return;
    setDownloadingPdf(true);
    setErrorMsg('');
    try {
      const res = await fetch('/api/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          material_ids: ids,
          requirements: buildPayload(form),
        }),
      });
      if (!res.ok) {
        throw new Error('Could not generate PDF report.');
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'refraciq-engineering-report.pdf';
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setStatusAnnouncement('Engineering PDF report downloaded.');
    } catch (err) {
      setErrorMsg(err.message || 'Failed to download PDF report.');
    } finally {
      setDownloadingPdf(false);
    }
  }

  function handleToggleDraft(id) {
    setDraftCompareIds((prev) => {
      if (prev.includes(id)) {
        return prev.filter((x) => x !== id);
      }
      if (prev.length >= 6) {
        return prev;
      }
      return [...prev, id];
    });
  }

  function openCompareModal() {
    setErrorMsg('');
    compareDialogRef.current?.showModal();
  }

  function isOutsideDialog(event, dialog) {
    const rect = dialog.getBoundingClientRect();
    return (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    );
  }

  const recommendedIds = new Set(
    (recommendation?.recommended_materials || []).map((item) => item.material.id)
  );

  const filteredCatalog = catalog.filter((item) => {
    if (!catalogSearch.trim()) return true;
    const q = catalogSearch.trim().toLowerCase();
    return (
      item.id.toLowerCase().includes(q) ||
      item.name.toLowerCase().includes(q) ||
      item.family.toLowerCase().includes(q) ||
      (item.aliases && item.aliases.toLowerCase().includes(q))
    );
  });

  const comparedIds = comparison?.material_ids || [];

  return (
    <>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <header className="app-header">
        <div className="header-inner">
          <div className="brand-lockup">
            <img
              src="/refraciq-logo.svg"
              alt="RefracIQ logo"
              className="brand-logo"
              width={44}
              height={44}
            />
            <div>
              <h1 className="brand-title">RefracIQ</h1>
              <p className="brand-subtitle">Refractory Materials Intelligence &amp; Selection</p>
            </div>
          </div>

          <div className="header-actions">
            <button
              type="button"
              className="btn btn-accent-outline"
              onClick={openCompareModal}
            >
              Compare Materials
            </button>
          </div>
        </div>
      </header>

      <main id="main-content" className="workspace-grid" tabIndex={-1}>
        <div className="visually-hidden" aria-live="polite">
          {statusAnnouncement}
        </div>

        {/* Column 1: Operating Requirements */}
        <section className="panel" aria-labelledby={formHeadingId}>
          <p className="panel-kicker">1. Operating Parameters</p>
          <h2 id={formHeadingId}>Application Requirements</h2>
          <p className="section-subtitle">
            Please select your operating environment and constraints to begin.
          </p>

          <form onSubmit={runRecommendation} noValidate>
            <fieldset>
              <legend>Environment &amp; Thermal Conditions</legend>

              <div className="field">
                <label htmlFor="furnace-type">Operating environment / furnace</label>
                <select
                  id="furnace-type"
                  name="furnace_type"
                  required
                  value={form.furnace_type}
                  onChange={(e) => setForm({ ...form, furnace_type: e.target.value })}
                >
                  <option value="">Please select operating environment…</option>
                  {(metadata?.furnace_types || []).map((ft) => (
                    <option key={ft} value={ft}>
                      {ft}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label htmlFor="temperature-c">Operating temperature (°C)</label>
                <span id="temp-hint" className="field-hint">
                  Enter required service temperature (0–3000 °C)
                </span>
                <input
                  id="temperature-c"
                  name="temperature_c"
                  type="number"
                  min={0}
                  max={3000}
                  step={10}
                  required
                  placeholder="Enter temperature (e.g. 1550)"
                  aria-describedby="temp-hint"
                  value={form.temperature_c}
                  onChange={(e) => setForm({ ...form, temperature_c: e.target.value })}
                />
              </div>

              <div className="field">
                <label htmlFor="slag-chemistry">Slag / chemical environment</label>
                <select
                  id="slag-chemistry"
                  name="slag_chemistry"
                  required
                  value={form.slag_chemistry}
                  onChange={(e) => setForm({ ...form, slag_chemistry: e.target.value })}
                >
                  <option value="">Please select slag chemistry…</option>
                  {(metadata?.slag_chemistries || []).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label htmlFor="atmosphere">Atmosphere</label>
                <select
                  id="atmosphere"
                  name="atmosphere"
                  required
                  value={form.atmosphere}
                  onChange={(e) => setForm({ ...form, atmosphere: e.target.value })}
                >
                  <option value="">Please select atmosphere…</option>
                  {(metadata?.atmospheres || []).map((atm) => (
                    <option key={atm} value={atm}>
                      {atm}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label htmlFor="thermal-cycling">Thermal cycling severity</label>
                <select
                  id="thermal-cycling"
                  name="thermal_cycling"
                  required
                  value={form.thermal_cycling}
                  onChange={(e) => setForm({ ...form, thermal_cycling: e.target.value })}
                >
                  <option value="">Please select thermal cycling…</option>
                  {(metadata?.thermal_cycling_levels || []).map((tc) => (
                    <option key={tc.id} value={tc.id}>
                      {tc.label}
                    </option>
                  ))}
                </select>
              </div>
            </fieldset>

            <fieldset>
              <legend>Optional Mechanical &amp; Physical Limits</legend>

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={form.use_max_density}
                  onChange={(e) => setForm({ ...form, use_max_density: e.target.checked })}
                />
                <span>Set maximum bulk density</span>
              </label>
              {form.use_max_density && (
                <div className="field">
                  <label htmlFor="max-density">Max density (g/cm³)</label>
                  <input
                    id="max-density"
                    type="number"
                    min={0.1}
                    max={10}
                    step={0.1}
                    placeholder="e.g. 3.0"
                    value={form.max_density_g_cm3}
                    onChange={(e) => setForm({ ...form, max_density_g_cm3: e.target.value })}
                  />
                </div>
              )}

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={form.use_min_ccs}
                  onChange={(e) => setForm({ ...form, use_min_ccs: e.target.checked })}
                />
                <span>Set minimum CCS (MPa)</span>
              </label>
              {form.use_min_ccs && (
                <div className="field">
                  <label htmlFor="min-ccs">Minimum CCS (MPa)</label>
                  <input
                    id="min-ccs"
                    type="number"
                    min={0}
                    max={500}
                    step={5}
                    placeholder="e.g. 50"
                    value={form.min_ccs_mpa}
                    onChange={(e) => setForm({ ...form, min_ccs_mpa: e.target.value })}
                  />
                </div>
              )}

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={form.use_min_shock}
                  onChange={(e) => setForm({ ...form, use_min_shock: e.target.checked })}
                />
                <span>Set minimum thermal shock cycles</span>
              </label>
              {form.use_min_shock && (
                <div className="field">
                  <label htmlFor="min-shock">Minimum cycles</label>
                  <input
                    id="min-shock"
                    type="number"
                    min={1}
                    max={200}
                    placeholder="e.g. 15"
                    value={form.min_thermal_shock_cycles}
                    onChange={(e) =>
                      setForm({ ...form, min_thermal_shock_cycles: e.target.value })
                    }
                  />
                </div>
              )}

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={form.require_electrical_insulation}
                  onChange={(e) =>
                    setForm({ ...form, require_electrical_insulation: e.target.checked })
                  }
                />
                <span>Electrical insulation required</span>
              </label>

              <div className="field">
                <label htmlFor="top-count">Recommendations to return</label>
                <select
                  id="top-count"
                  value={form.top_materials}
                  onChange={(e) => setForm({ ...form, top_materials: Number(e.target.value) })}
                >
                  <option value={3}>3 materials</option>
                  <option value={4}>4 materials</option>
                </select>
              </div>
            </fieldset>

            <button type="submit" className="btn btn-primary" disabled={loadingRec}>
              {loadingRec ? 'Running Recommender…' : 'Run Recommender Engine'}
            </button>
          </form>
        </section>

        {/* Column 2: Recommended Materials */}
        <section className="panel" aria-labelledby="candidates-heading">
          <p className="panel-kicker">2. Recommended Materials</p>
          <div className="toolbar">
            <div>
              <h2 id="candidates-heading" className="section-heading">
                Candidate Matches
              </h2>
              <p className="section-subtitle">
                {recommendation
                  ? `Top ${recommendation.recommended_materials.length} matches from ${catalog.length} catalog materials.`
                  : 'Waiting for your operating requirements.'}
              </p>
            </div>
          </div>

          {errorMsg && (
            <div role="alert" className="error-banner">
              {errorMsg}
            </div>
          )}

          {loadingRec && (
            <div className="status-banner">
              <span>Evaluating catalog against your requirements…</span>
              <progress style={{ width: '100%', marginTop: '0.4rem' }} />
            </div>
          )}

          {!recommendation && !loadingRec && (
            <div className="empty-state">
              <p>
                Please select your operating environment, temperature, slag chemistry, atmosphere, and
                thermal cycling on the left, then click <strong>Run Recommender Engine</strong>.
              </p>
            </div>
          )}

          {recommendation && (
            <>
              <div className="stack-sm">
                {recommendation.recommended_materials.map((item, idx) => {
                  const mat = item.material;
                  const isCompared = comparedIds.includes(mat.id);
                  return (
                    <article
                      key={mat.id}
                      className={`card ${isCompared ? 'card-compared' : ''}`}
                    >
                      <div className="card-top">
                        <div>
                          <span className="card-meta">
                            #{idx + 1} &middot; {mat.id} &middot; {mat.family}
                          </span>
                          <h3 className="card-title">{mat.name}</h3>
                        </div>
                        <span className="score-pill">{item.suitability_score}% Match</span>
                      </div>

                      <div>
                        <span className={STATUS_BADGE[item.overall_status] || 'badge badge-info'}>
                          {item.overall_status}
                        </span>
                      </div>

                      <dl className="spec-list">
                        <div>
                          <dt>Max Temp</dt>
                          <dd>{mat.max_service_c ?? 'Insufficient data'} °C</dd>
                        </div>
                        <div>
                          <dt>CCS</dt>
                          <dd>{mat.ccs_mpa ?? 'Insufficient data'} MPa</dd>
                        </div>
                        <div>
                          <dt>Density</dt>
                          <dd>{mat.bulk_density_g_cm3 ?? 'Insufficient data'} g/cm³</dd>
                        </div>
                        <div>
                          <dt>Shock Cycles</dt>
                          <dd>{mat.thermal_shock_cycles ?? 'Insufficient data'}</dd>
                        </div>
                        <div>
                          <dt>k @ 1000°C</dt>
                          <dd>{mat.k_1000_w_mk ?? 'Insufficient data'} W/m·K</dd>
                        </div>
                        <div>
                          <dt>Porosity</dt>
                          <dd>{mat.open_porosity_pct ?? 'Insufficient data'} %</dd>
                        </div>
                      </dl>

                      {item.reasons.length > 0 && (
                        <ul className="compact-list">
                          {item.reasons.slice(0, 2).map((r, i) => (
                            <li key={i}>{r}</li>
                          ))}
                        </ul>
                      )}
                    </article>
                  );
                })}
              </div>

              <details className="panel-details" style={{ marginTop: '1rem' }}>
                <summary>Top 3 Refractory Families &amp; Compatibility Notes</summary>
                <div className="stack-sm" style={{ marginTop: '0.75rem' }}>
                  {recommendation.top_families.map((fam, idx) => (
                    <div key={fam.family} className="card">
                      <div className="card-top">
                        <div>
                          <span className="card-meta">Family #{idx + 1}</span>
                          <h3 className="card-title">{fam.display_name}</h3>
                        </div>
                        <span className="score-pill">{fam.suitability_score}/100</span>
                      </div>
                      <div className="score-bar-track" aria-hidden="true">
                        <div
                          className="score-bar-fill"
                          style={{ width: `${fam.suitability_score}%` }}
                        />
                      </div>
                      <div className="card-meta">
                        ML feature match: {fam.ml_probability_pct}% &middot; Top grade:{' '}
                        {fam.representative_material_id}
                      </div>
                      <ul className="compact-list">
                        {fam.chemical_compatibility_concerns.map((c, i) => (
                          <li key={i}>{c}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </details>
            </>
          )}
        </section>

        {/* Column 3: Side-by-Side Material Comparison (on the side, user-triggered) */}
        <section className="panel compare-column" aria-labelledby="comparison-heading">
          <p className="panel-kicker">3. Side-by-Side Material Comparison</p>
          <div className="toolbar">
            <div>
              <h2 id="comparison-heading" className="section-heading">
                Comparison Matrix
              </h2>
              <p className="section-subtitle">
                {comparison
                  ? `Comparing ${comparison.items.length} selected materials`
                  : 'Select 2 or more materials to inspect all data side by side.'}
              </p>
            </div>
            <button
              type="button"
              className="btn btn-accent-outline"
              onClick={openCompareModal}
            >
              {comparison ? 'Change Materials' : 'Compare Materials'}
            </button>
          </div>

          {loadingCompare && (
            <div className="status-banner">
              <span>Fetching catalog &amp; enrichment data…</span>
              <progress style={{ width: '100%', marginTop: '0.4rem' }} />
            </div>
          )}

          {!comparison && !loadingCompare && (
            <div className="empty-state">
              <p>
                No materials selected for comparison yet. Click <strong>Compare Materials</strong> to
                pick among your recommended materials or browse the full {catalog.length}-material
                catalog.
              </p>
              <button
                type="button"
                className="btn btn-primary"
                style={{ width: 'auto' }}
                onClick={openCompareModal}
              >
                Click Here to Compare
              </button>
            </div>
          )}

          {comparison && (
            <>
              {/* Visual Comparison Matrix Bars */}
              <div className="matrix-card">
                <div className="matrix-header">
                  <h3>Property Comparison</h3>
                  <span className="vs-pill">
                    {comparison.items.map((e) => e.material.id).join(' vs. ')}
                  </span>
                </div>

                {COMPARISON_BAR_METRICS.map((metric) => (
                  <div key={metric.key} className="metric-row">
                    <div className="metric-label">{metric.label}</div>
                    <div className="metric-bars-grid">
                      {comparison.items.map((entry, idx) => {
                        const rawVal = entry.material[metric.key];
                        const hasVal = rawVal !== null && rawVal !== undefined;
                        const pct = hasVal
                          ? Math.min(100, Math.max(6, Math.round((Number(rawVal) / metric.ceiling) * 100)))
                          : 0;
                        return (
                          <div key={entry.material.id}>
                            <div className="metric-bar-head">
                              <span className="metric-bar-name">{entry.material.name}</span>
                              <strong>
                                {hasVal ? `${rawVal} ${metric.unit}` : 'Insufficient data'}
                              </strong>
                            </div>
                            <div className="metric-bar-track" aria-hidden="true">
                              <div
                                className={`metric-bar-fill-${idx % 4}`}
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>

              {/* PROS & CONS Side-by-Side Comparison */}
              <div className="matrix-card">
                <div className="matrix-header">
                  <h3>PROS &amp; CONS Side-by-Side Comparison</h3>
                </div>
                <div className="pros-cons-grid">
                  {comparison.items.map((entry) => (
                    <article key={entry.material.id} className="card">
                      <div className="card-top">
                        <div>
                          <span className="card-meta">{entry.material.id}</span>
                          <h4 className="card-title">{entry.material.name}</h4>
                        </div>
                        <span className={STATUS_BADGE[entry.screening.overall] || 'badge badge-info'}>
                          {entry.screening.score}%
                        </span>
                      </div>

                      <p className="pros-title">PROS</p>
                      <ul className="pros-list">
                        {(entry.pros?.length ? entry.pros : ['No verified passing checks under current filter']).map(
                          (p, i) => (
                            <li key={i}>{p}</li>
                          )
                        )}
                      </ul>

                      <p className="cons-title">CONS &amp; DATA GAPS</p>
                      <ul className="cons-list">
                        {(entry.cons?.length ? entry.cons : ['No flagged concerns in current screening']).map(
                          (c, i) => (
                            <li key={i}>{c}</li>
                          )
                        )}
                      </ul>
                    </article>
                  ))}
                </div>
              </div>

              {comparison.enrichment?.llm_summary && (
                <div className="status-banner">
                  <strong>External Agent Notes:</strong>
                  <p style={{ margin: '0.35rem 0 0', whiteSpace: 'pre-wrap' }}>
                    {comparison.enrichment.llm_summary}
                  </p>
                </div>
              )}

              <p className="card-meta" style={{ marginBottom: '0.75rem' }}>
                {comparison.enrichment?.note}
              </p>

              {/* Complete Properties, Crystal Structure & Missing Data Table */}
              <details className="panel-details" open>
                <summary>All Catalog Properties, Crystal Structure &amp; Screening Data</summary>
                <div
                  tabIndex={0}
                  role="region"
                  aria-labelledby={compareCaptionId}
                  className="table-wrapper"
                >
                  <table>
                    <caption id={compareCaptionId}>
                      Complete comparison data (missing fields marked Insufficient data)
                    </caption>
                    <thead>
                      <tr>
                        <th scope="col">Property</th>
                        {comparison.items.map((entry) => (
                          <th key={entry.material.id} scope="col">
                            {entry.material.id} — {entry.material.name}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {comparison.property_rows.map((propRow) => (
                        <tr key={propRow.key}>
                          <th scope="row">{propRow.label}</th>
                          {comparison.items.map((entry) => {
                            const mid = entry.material.id;
                            const val = propRow.values[mid];
                            const isMissing = val === null || val === undefined || val === '';
                            return (
                              <td
                                key={mid}
                                data-label={`${entry.material.id} (${propRow.label})`}
                                className={isMissing ? 'missing-cell' : undefined}
                              >
                                {isMissing ? 'Insufficient data' : String(val)}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                      <tr>
                        <th scope="row">Crystal Structure</th>
                        {comparison.items.map((entry) => (
                          <td
                            key={entry.material.id}
                            data-label={`${entry.material.id} (Crystal Structure)`}
                          >
                            {entry.crystal_structure}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <th scope="row">Electrical Insulation</th>
                        {comparison.items.map((entry) => (
                          <td
                            key={entry.material.id}
                            data-label={`${entry.material.id} (Electrical Insulation)`}
                          >
                            {entry.electrical_insulation_note}
                          </td>
                        ))}
                      </tr>
                      <tr>
                        <th scope="row">Recommended Further Tests</th>
                        {comparison.items.map((entry) => (
                          <td
                            key={entry.material.id}
                            data-label={`${entry.material.id} (Further Tests)`}
                          >
                            <ul className="compact-list">
                              {entry.missing_audit.further_testing.slice(0, 3).map((t, i) => (
                                <li key={i}>{t}</li>
                              ))}
                            </ul>
                          </td>
                        ))}
                      </tr>
                    </tbody>
                  </table>
                </div>
              </details>

              <button
                type="button"
                className="btn btn-secondary"
                style={{ width: '100%' }}
                disabled={downloadingPdf}
                onClick={handleDownloadPdf}
              >
                {downloadingPdf ? 'Generating PDF…' : 'Export Comparison Report (PDF)'}
              </button>
            </>
          )}
        </section>
      </main>

      {/* Native Accessible Modal Dialog for Selecting Materials to Compare */}
      <dialog
        ref={compareDialogRef}
        aria-labelledby={compareTitleId}
        onPointerDown={(e) => {
          pointerOutsideRef.current = isOutsideDialog(e, e.currentTarget);
        }}
        onPointerUp={(e) => {
          if (pointerOutsideRef.current && isOutsideDialog(e, e.currentTarget)) {
            e.currentTarget.close('backdrop');
          }
        }}
      >
        <div className="dialog-header">
          <h1 id={compareTitleId}>Select Materials to Compare (2–6)</h1>
          <button
            type="button"
            className="btn btn-secondary"
            aria-label="Close comparison selector"
            onClick={() => compareDialogRef.current?.close('cancel')}
          >
            Close
          </button>
        </div>

        <div className="dialog-body">
          {recommendation?.recommended_materials?.length > 0 && (
            <div style={{ marginBottom: '1.1rem' }}>
              <strong style={{ fontSize: '0.9rem' }}>
                Select from Recommended Materials
              </strong>
              <div className="catalog-pick-list" role="group" aria-label="Recommended materials">
                {recommendation.recommended_materials.map((recItem) => {
                  const item = recItem.material;
                  const checked = draftCompareIds.includes(item.id);
                  return (
                    <label
                      key={item.id}
                      className={`pick-item ${checked ? 'pick-item-active' : ''}`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => handleToggleDraft(item.id)}
                      />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: '0.86rem' }}>{item.name}</div>
                        <div className="card-meta">
                          {item.id} &middot; {recItem.suitability_score}% Match &middot;{' '}
                          {item.max_service_c ?? 'N/A'} °C
                        </div>
                      </div>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          <search>
            <div className="field">
              <label htmlFor="catalog-search">
                Or browse all {catalog.length} catalog materials (e.g., alumina, zirconia, SiC, magnesia)
              </label>
              <input
                id="catalog-search"
                type="search"
                autoFocus
                placeholder="Search by material name, ID, family, or alias…"
                value={catalogSearch}
                onChange={(e) => setCatalogSearch(e.target.value)}
              />
            </div>
          </search>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={useLlmAgent}
              onChange={(e) => setUseLlmAgent(e.target.checked)}
            />
            <span>
              Include LLM Agent enrichment (uses GEMINI_API_KEY, GROQ_API_KEY, or OPENAI_API_KEY from .env if configured)
            </span>
          </label>

          <div className="catalog-pick-list" role="group" aria-label="Full catalog materials">
            {filteredCatalog
              .filter((item) => !recommendedIds.has(item.id) || catalogSearch.trim() !== '')
              .slice(0, 48)
              .map((item) => {
                const checked = draftCompareIds.includes(item.id);
                return (
                  <label
                    key={item.id}
                    className={`pick-item ${checked ? 'pick-item-active' : ''}`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => handleToggleDraft(item.id)}
                    />
                    <div>
                      <div style={{ fontWeight: 600, fontSize: '0.86rem' }}>{item.name}</div>
                      <div className="card-meta">
                        {item.id} &middot; {item.family} &middot; {item.max_service_c ?? 'N/A'} °C
                      </div>
                    </div>
                  </label>
                );
              })}
          </div>
        </div>

        <div className="dialog-footer">
          <span className="card-meta">
            Selected ({draftCompareIds.length}):{' '}
            <strong>{draftCompareIds.join(', ') || 'None yet — pick at least 2'}</strong>
          </span>
          <div className="toolbar-actions">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setDraftCompareIds([])}
            >
              Clear
            </button>
            <button
              type="button"
              className="btn btn-primary"
              style={{ width: 'auto' }}
              disabled={draftCompareIds.length < 2 || loadingCompare}
              onClick={() => runComparison(draftCompareIds, useLlmAgent)}
            >
              {loadingCompare ? 'Comparing…' : `Compare (${draftCompareIds.length})`}
            </button>
          </div>
        </div>
      </dialog>
    </>
  );
}

#!/usr/bin/env python3
"""
CSV to HTML Reporter
Génère un rapport HTML interactif complet à partir d'un fichier CSV.
Usage: python csv_reporter.py <fichier.csv> [--output rapport.html] [--title "Mon Rapport"]
"""

import csv
import sys
import os
import json
import argparse
from datetime import datetime
from collections import defaultdict


# ─── Parsing ─────────────────────────────────────────────────────────────────

def load_csv(filepath, delimiter=None):
    """Charge le CSV et détecte automatiquement le délimiteur."""
    with open(filepath, newline="", encoding="utf-8-sig") as f:
        sample = f.read(4096)
        if delimiter is None:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            delimiter = dialect.delimiter
        f.seek(0)
        reader = csv.DictReader(f, delimiter=delimiter)
        rows = [row for row in reader]
        headers = reader.fieldnames or []
    return headers, rows


def classify_columns(headers, rows):
    """Retourne deux listes : colonnes numériques et colonnes texte."""
    numeric, textual = [], []
    for col in headers:
        values = [r[col] for r in rows if r.get(col, "").strip()]
        parsed = 0
        for v in values:
            try:
                float(v.replace(",", ".").replace(" ", "").replace("\xa0", ""))
                parsed += 1
            except ValueError:
                pass
        if parsed / max(len(values), 1) >= 0.8:
            numeric.append(col)
        else:
            textual.append(col)
    return numeric, textual


def to_float(value):
    try:
        return float(str(value).replace(",", ".").replace(" ", "").replace("\xa0", ""))
    except ValueError:
        return None


def compute_stats(col, rows):
    values = [to_float(r.get(col, "")) for r in rows]
    values = [v for v in values if v is not None]
    if not values:
        return {}
    total = sum(values)
    mean = total / len(values)
    minimum = min(values)
    maximum = max(values)
    sorted_v = sorted(values)
    n = len(sorted_v)
    median = (sorted_v[n // 2] if n % 2 else (sorted_v[n // 2 - 1] + sorted_v[n // 2]) / 2)
    return {
        "count": len(values),
        "total": round(total, 2),
        "mean": round(mean, 2),
        "median": round(median, 2),
        "min": round(minimum, 2),
        "max": round(maximum, 2),
    }


def group_by(col_group, col_value, rows):
    """Agrège (somme) col_value par valeur de col_group."""
    groups = defaultdict(float)
    for r in rows:
        key = r.get(col_group, "—")
        val = to_float(r.get(col_value, ""))
        if val is not None:
            groups[key] += val
    return dict(sorted(groups.items(), key=lambda x: -x[1])[:20])  # top 20


# ─── HTML builder ─────────────────────────────────────────────────────────────

CHART_COLORS = [
    "#4f86f7", "#f76c4f", "#4ff7a0", "#f7c94f", "#a04ff7",
    "#4ff7f7", "#f74fa0", "#7af74f", "#f74f4f", "#4f4ff7",
]

CHART_COLORS_ALPHA = [c + "cc" for c in CHART_COLORS]


def fmt(value):
    """Formate un nombre avec séparateurs de milliers."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int):
        return f"{value:,}".replace(",", "\u202f")
    return f"{value:,.2f}".replace(",", "\u202f")


def build_html(filepath, headers, rows, numeric_cols, text_cols, title, stats_map):
    filename = os.path.basename(filepath)
    generated = datetime.now().strftime("%d/%m/%Y à %H:%M")
    total_rows = len(rows)

    # ── KPI cards ──────────────────────────────────────────────────────────────
    kpi_html = ""
    for col in numeric_cols[:6]:
        s = stats_map.get(col, {})
        if not s:
            continue
        kpi_html += f"""
        <div class="kpi-card">
          <div class="kpi-label">{col}</div>
          <div class="kpi-value">{fmt(s['total'])}</div>
          <div class="kpi-sub">
            Moy. {fmt(s['mean'])} &nbsp;·&nbsp;
            Min {fmt(s['min'])} &nbsp;·&nbsp;
            Max {fmt(s['max'])}
          </div>
        </div>"""

    # ── Charts data ────────────────────────────────────────────────────────────
    charts_js = ""
    charts_html = ""
    chart_idx = 0

    # Bar / Line charts : top 3 numeric cols grouped by first text col
    if text_cols and numeric_cols:
        group_col = text_cols[0]
        for num_col in numeric_cols[:4]:
            grouped = group_by(group_col, num_col, rows)
            if len(grouped) < 2:
                continue
            cid = f"chart_{chart_idx}"
            chart_idx += 1
            labels = json.dumps(list(grouped.keys()))
            data = json.dumps([round(v, 2) for v in grouped.values()])
            color = CHART_COLORS[chart_idx % len(CHART_COLORS)]
            chart_type = "bar" if len(grouped) <= 12 else "line"
            charts_html += f"""
            <div class="chart-card">
              <h3 class="chart-title">{num_col} par {group_col}</h3>
              <canvas id="{cid}"></canvas>
            </div>"""
            charts_js += f"""
            new Chart(document.getElementById('{cid}'), {{
              type: '{chart_type}',
              data: {{
                labels: {labels},
                datasets: [{{
                  label: '{num_col}',
                  data: {data},
                  backgroundColor: '{color}cc',
                  borderColor: '{color}',
                  borderWidth: 2,
                  borderRadius: 4,
                  tension: 0.4,
                  fill: false
                }}]
              }},
              options: {{
                responsive: true,
                plugins: {{
                  legend: {{ display: false }},
                  tooltip: {{ callbacks: {{
                    label: ctx => ' ' + ctx.parsed.y.toLocaleString('fr-FR', {{maximumFractionDigits: 2}})
                  }}}}
                }},
                scales: {{
                  x: {{ ticks: {{ maxRotation: 45 }} }},
                  y: {{ beginAtZero: true }}
                }}
              }}
            }});\n"""

    # Pie chart : répartition de la première colonne numérique
    if text_cols and numeric_cols:
        group_col = text_cols[0]
        num_col = numeric_cols[0]
        grouped = group_by(group_col, num_col, rows)
        if len(grouped) >= 2:
            cid = f"chart_{chart_idx}"
            chart_idx += 1
            labels = json.dumps(list(grouped.keys()))
            data = json.dumps([round(v, 2) for v in grouped.values()])
            colors = json.dumps(CHART_COLORS[:len(grouped)])
            charts_html += f"""
            <div class="chart-card chart-card--pie">
              <h3 class="chart-title">Répartition {num_col} / {group_col}</h3>
              <canvas id="{cid}"></canvas>
            </div>"""
            charts_js += f"""
            new Chart(document.getElementById('{cid}'), {{
              type: 'doughnut',
              data: {{
                labels: {labels},
                datasets: [{{
                  data: {data},
                  backgroundColor: {colors},
                  borderWidth: 2
                }}]
              }},
              options: {{
                responsive: true,
                plugins: {{
                  legend: {{ position: 'right' }},
                  tooltip: {{ callbacks: {{
                    label: ctx => ' ' + ctx.label + ': ' + ctx.parsed.toLocaleString('fr-FR', {{maximumFractionDigits: 2}})
                  }}}}
                }}
              }}
            }});\n"""

    # ── Stats table ────────────────────────────────────────────────────────────
    stats_table = ""
    if stats_map:
        stats_table = """
        <section class="section">
          <h2 class="section-title">Statistiques descriptives</h2>
          <div class="table-wrap">
            <table class="data-table" id="stats-table">
              <thead><tr>
                <th>Colonne</th><th>Lignes</th><th>Total</th>
                <th>Moyenne</th><th>Médiane</th><th>Min</th><th>Max</th>
              </tr></thead><tbody>"""
        for col, s in stats_map.items():
            stats_table += f"""
              <tr>
                <td><strong>{col}</strong></td>
                <td>{s['count']}</td>
                <td>{fmt(s['total'])}</td>
                <td>{fmt(s['mean'])}</td>
                <td>{fmt(s['median'])}</td>
                <td>{fmt(s['min'])}</td>
                <td>{fmt(s['max'])}</td>
              </tr>"""
        stats_table += "</tbody></table></div></section>"

    # ── Data table ─────────────────────────────────────────────────────────────
    thead = "".join(f"<th onclick=\"sortTable('data-table',{i})\">{h} <span class='sort-icon'>⇅</span></th>"
                    for i, h in enumerate(headers))

    tbody_rows = []
    for r in rows:
        cells = "".join(f"<td>{r.get(h, '')}</td>" for h in headers)
        tbody_rows.append(f"<tr>{cells}</tr>")
    tbody = "\n".join(tbody_rows)

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.2/dist/chart.umd.min.js"></script>
<style>
  :root {{
    --bg: #f0f2f8;
    --surface: #ffffff;
    --primary: #4f86f7;
    --primary-dark: #2563eb;
    --text: #1e2440;
    --muted: #6b7280;
    --border: #e5e7eb;
    --radius: 12px;
    --shadow: 0 2px 12px rgba(0,0,0,.08);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: var(--bg); color: var(--text); }}

  /* Header */
  .header {{ background: linear-gradient(135deg, #1e3a8a 0%, #4f86f7 100%); color: #fff; padding: 2rem 2.5rem; }}
  .header h1 {{ font-size: 1.8rem; font-weight: 700; }}
  .header p {{ opacity: .75; margin-top: .4rem; font-size: .9rem; }}

  /* Layout */
  .container {{ max-width: 1400px; margin: 0 auto; padding: 2rem 1.5rem; }}
  .section {{ background: var(--surface); border-radius: var(--radius); box-shadow: var(--shadow); padding: 1.5rem; margin-bottom: 2rem; }}
  .section-title {{ font-size: 1.1rem; font-weight: 700; color: var(--primary-dark); margin-bottom: 1.25rem; border-bottom: 2px solid var(--border); padding-bottom: .6rem; }}

  /* KPI Cards */
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 1rem; margin-bottom: 2rem; }}
  .kpi-card {{ background: var(--surface); border-radius: var(--radius); box-shadow: var(--shadow); padding: 1.25rem 1.5rem; border-left: 4px solid var(--primary); }}
  .kpi-label {{ font-size: .78rem; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); font-weight: 600; }}
  .kpi-value {{ font-size: 1.9rem; font-weight: 800; color: var(--primary-dark); margin: .3rem 0; }}
  .kpi-sub {{ font-size: .75rem; color: var(--muted); }}

  /* Charts */
  .charts-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 1.25rem; margin-bottom: 2rem; }}
  .chart-card {{ background: var(--surface); border-radius: var(--radius); box-shadow: var(--shadow); padding: 1.25rem; }}
  .chart-card--pie {{ grid-column: span 1; }}
  .chart-title {{ font-size: .95rem; font-weight: 600; color: var(--text); margin-bottom: 1rem; }}

  /* Tables */
  .table-wrap {{ overflow-x: auto; }}
  .data-table {{ width: 100%; border-collapse: collapse; font-size: .85rem; }}
  .data-table th {{ background: #f1f5fd; color: var(--primary-dark); padding: .65rem .9rem; text-align: left; cursor: pointer; white-space: nowrap; user-select: none; border-bottom: 2px solid var(--border); }}
  .data-table th:hover {{ background: #dde8fc; }}
  .sort-icon {{ opacity: .4; font-size: .75rem; }}
  .data-table td {{ padding: .6rem .9rem; border-bottom: 1px solid var(--border); }}
  .data-table tbody tr:hover {{ background: #f5f8ff; }}
  .data-table tbody tr:nth-child(even) {{ background: #fafbff; }}

  /* Search & controls */
  .controls {{ display: flex; gap: .75rem; flex-wrap: wrap; margin-bottom: 1rem; align-items: center; }}
  .search-input {{ flex: 1; min-width: 220px; padding: .55rem 1rem; border: 1px solid var(--border); border-radius: 8px; font-size: .9rem; outline: none; transition: border .2s; }}
  .search-input:focus {{ border-color: var(--primary); box-shadow: 0 0 0 3px rgba(79,134,247,.15); }}
  .badge {{ background: #e8f0fe; color: var(--primary-dark); border-radius: 99px; padding: .2rem .75rem; font-size: .8rem; font-weight: 600; }}
  .btn {{ padding: .55rem 1.1rem; border: none; border-radius: 8px; cursor: pointer; font-size: .85rem; font-weight: 600; transition: .15s; }}
  .btn-primary {{ background: var(--primary); color: #fff; }}
  .btn-primary:hover {{ background: var(--primary-dark); }}
  .btn-outline {{ background: transparent; border: 1px solid var(--border); color: var(--text); }}
  .btn-outline:hover {{ background: var(--bg); }}

  /* Pagination */
  .pagination {{ display: flex; justify-content: center; gap: .5rem; margin-top: 1rem; flex-wrap: wrap; }}
  .page-btn {{ padding: .35rem .75rem; border: 1px solid var(--border); border-radius: 6px; cursor: pointer; background: var(--surface); font-size: .82rem; transition: .15s; }}
  .page-btn:hover, .page-btn.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}

  /* Footer */
  .footer {{ text-align: center; color: var(--muted); font-size: .8rem; padding: 2rem; }}
</style>
</head>
<body>

<div class="header">
  <h1>{title}</h1>
  <p>Source : {filename} &nbsp;·&nbsp; {total_rows} lignes &nbsp;·&nbsp; {len(headers)} colonnes &nbsp;·&nbsp; Généré le {generated}</p>
</div>

<div class="container">

  <!-- KPIs -->
  <div class="kpi-grid">{kpi_html}</div>

  <!-- Charts -->
  {f'<div class="charts-grid">{charts_html}</div>' if charts_html else ''}

  <!-- Stats -->
  {stats_table}

  <!-- Data Table -->
  <section class="section">
    <h2 class="section-title">Données complètes</h2>
    <div class="controls">
      <input class="search-input" id="search" type="text" placeholder="🔍  Rechercher dans les données…" oninput="filterTable()">
      <span class="badge" id="row-count">{total_rows} lignes</span>
      <button class="btn btn-outline" onclick="exportCSV()">⬇ Exporter CSV</button>
      <button class="btn btn-primary" onclick="window.print()">🖨 Imprimer</button>
    </div>
    <div class="table-wrap">
      <table class="data-table" id="data-table">
        <thead><tr>{thead}</tr></thead>
        <tbody id="table-body">{tbody}</tbody>
      </table>
    </div>
    <div class="pagination" id="pagination"></div>
  </section>

</div>

<div class="footer">
  Rapport généré avec <strong>csv_reporter.py</strong> · {generated}
</div>

<script>
// ── Chart.js ──────────────────────────────────────────────────────────────────
{charts_js}

// ── Pagination ────────────────────────────────────────────────────────────────
const PAGE_SIZE = 50;
let allRows = Array.from(document.querySelectorAll('#table-body tr'));
let filteredRows = [...allRows];
let currentPage = 1;

function renderPage(page) {{
  currentPage = page;
  const start = (page - 1) * PAGE_SIZE;
  allRows.forEach(r => r.style.display = 'none');
  filteredRows.slice(start, start + PAGE_SIZE).forEach(r => r.style.display = '');
  renderPagination();
}}

function renderPagination() {{
  const total = Math.ceil(filteredRows.length / PAGE_SIZE);
  const pg = document.getElementById('pagination');
  pg.innerHTML = '';
  if (total <= 1) return;
  for (let i = 1; i <= total; i++) {{
    const btn = document.createElement('button');
    btn.className = 'page-btn' + (i === currentPage ? ' active' : '');
    btn.textContent = i;
    btn.onclick = () => renderPage(i);
    pg.appendChild(btn);
  }}
}}

// ── Search ────────────────────────────────────────────────────────────────────
function filterTable() {{
  const q = document.getElementById('search').value.toLowerCase();
  filteredRows = allRows.filter(r => r.textContent.toLowerCase().includes(q));
  document.getElementById('row-count').textContent = filteredRows.length + ' lignes';
  renderPage(1);
}}

// ── Sort ──────────────────────────────────────────────────────────────────────
const sortState = {{}};
function sortTable(tableId, colIdx) {{
  const dir = sortState[colIdx] = (sortState[colIdx] === 'asc') ? 'desc' : 'asc';
  filteredRows.sort((a, b) => {{
    const va = a.cells[colIdx]?.textContent.trim() || '';
    const vb = b.cells[colIdx]?.textContent.trim() || '';
    const na = parseFloat(va.replace(/\s/g, '').replace(',', '.'));
    const nb = parseFloat(vb.replace(/\s/g, '').replace(',', '.'));
    if (!isNaN(na) && !isNaN(nb)) return dir === 'asc' ? na - nb : nb - na;
    return dir === 'asc' ? va.localeCompare(vb, 'fr') : vb.localeCompare(va, 'fr');
  }});
  renderPage(1);
}}

// ── CSV Export ────────────────────────────────────────────────────────────────
function exportCSV() {{
  const headers = Array.from(document.querySelectorAll('#data-table thead th'))
    .map(th => th.textContent.replace('⇅','').trim());
  const rows = filteredRows.map(r =>
    Array.from(r.cells).map(c => '"' + c.textContent.replace(/"/g, '""') + '"')
  );
  const csv = [headers.join(','), ...rows.map(r => r.join(','))].join('\\n');
  const a = document.createElement('a');
  a.href = 'data:text/csv;charset=utf-8,' + encodeURIComponent('\\uFEFF' + csv);
  a.download = 'export.csv';
  a.click();
}}

// Init
renderPage(1);
</script>
</body>
</html>"""


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Génère un rapport HTML interactif à partir d'un fichier CSV."
    )
    parser.add_argument("csv_file", help="Chemin vers le fichier CSV")
    parser.add_argument("--output", "-o", default=None, help="Fichier HTML de sortie (défaut: <nom>.html)")
    parser.add_argument("--title", "-t", default=None, help="Titre du rapport")
    parser.add_argument("--delimiter", "-d", default=None, help="Délimiteur CSV (auto-détecté par défaut)")
    args = parser.parse_args()

    if not os.path.isfile(args.csv_file):
        print(f"[ERREUR] Fichier introuvable : {args.csv_file}", file=sys.stderr)
        sys.exit(1)

    output = args.output or os.path.splitext(args.csv_file)[0] + ".html"
    title = args.title or os.path.splitext(os.path.basename(args.csv_file))[0].replace("_", " ").title()

    print(f"[INFO] Chargement de {args.csv_file}…")
    headers, rows = load_csv(args.csv_file, args.delimiter)
    print(f"[INFO] {len(rows)} lignes · {len(headers)} colonnes")

    numeric_cols, text_cols = classify_columns(headers, rows)
    print(f"[INFO] Colonnes numériques : {numeric_cols}")
    print(f"[INFO] Colonnes texte      : {text_cols}")

    stats_map = {col: compute_stats(col, rows) for col in numeric_cols}

    html = build_html(args.csv_file, headers, rows, numeric_cols, text_cols, title, stats_map)

    with open(output, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"[OK] Rapport généré : {output}")


if __name__ == "__main__":
    main()

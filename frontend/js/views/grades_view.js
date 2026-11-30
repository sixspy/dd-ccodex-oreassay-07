window.OAGrades = {
  props: ["refreshKey"],
  data() { return { rows: [], err: "", loading: false, filter: "" }; },
  computed: {
    filtered() {
      const q = this.filter.trim().toLowerCase();
      if (!q) return this.rows;
      return this.rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    },
    officialCount() {
      return this.rows.filter((r) => r.cert_kind === "official" && r.status === "active").length;
    },
    shadowCount() {
      return this.rows.filter((r) => r.cert_kind === "shadow" && r.status === "active").length;
    },
    voidedCount() {
      return this.rows.filter((r) => r.status === "voided" || r.cert_kind === "voided").length;
    }
  },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      this.loading = true;
      try { this.rows = await OAApi.grades(); this.err = ""; }
      catch (e) { this.err = e.message; }
      finally { this.loading = false; }
    },
    rowClass(row) {
      if (row.status === "voided" || row.cert_kind === "voided") return "row-bad";
      if (row.cert_kind === "shadow") return "row-warn";
      if (row.cert_kind === "official" && row.status === "active") return "row-ok";
      return "";
    },
    kindLabel(row) {
      if (row.cert_kind === "shadow") return "shadow · 影子草案";
      if (row.cert_kind === "official") return "official · 正式证";
      return row.cert_kind;
    }
  },
  template: `
  <div class="view-grades">
    <div class="view-head">
      <h2 class="section-title">品位证台账</h2>
      <input class="filter-input" v-model="filter" placeholder="筛选关键字…" />
    </div>
    <div class="msg err" v-if="err">{{ err }}</div>
    <p class="hint" v-if="loading">加载中…</p>
    <template v-else>
      <div class="grid-cards">
        <div class="stat"><div class="k">正式证</div><div class="v">{{ officialCount }}</div></div>
        <div class="stat"><div class="k">影子草案</div><div class="v">{{ shadowCount }}</div></div>
        <div class="stat"><div class="k">已作废</div><div class="v">{{ voidedCount }}</div></div>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>code</th><th>sample_code</th><th>cert_kind</th><th>cu_grade</th><th>status</th></tr></thead>
          <tbody>
            <tr v-for="row in filtered" :key="row.id" :class="rowClass(row)">
              <td>{{ row.code }}</td><td>{{ row.sample_code }}</td><td>{{ kindLabel(row) }}</td><td>{{ row.cu_grade }}</td><td>{{ row.status }}</td>
            </tr>
          </tbody>
        </table>
        <p class="foot" v-if="!filtered.length">暂无记录。</p>
        <p class="foot">共 {{ filtered.length }} 条 · 接口 /api/grades</p>
      </div>
    </template>
    <section class="panel help">
      <h3>当班说明册</h3>
      <p>影子品位证不得在总览刷成已出证假绿：影子草案单列展示，永不计入正式证位。</p>
      <p>证类分栏求值：正式、影子、作废各栏分算，求值口径留痕可追责。</p>
    </section>
  </div>`
};

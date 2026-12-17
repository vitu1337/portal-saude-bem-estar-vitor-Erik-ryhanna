"""Execute python -m tests.navegador após instalar Playwright e Chromium."""
from threading import Thread
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from tests.test_app import Base, png_bytes


TELAS = [(320, 568), (360, 800), (390, 844), (412, 915), (768, 1024),
         (1024, 768), (1366, 768), (1920, 1080), (360, 860), (768, 860), (1366, 860)]


TRANSICOES = [(1920, 1080), (320, 568), (1920, 1080), (1366, 768), (360, 800),
              (1024, 768), (390, 844), (768, 1024), (320, 568)]


def conferir_grafico(page, completo=True):
    # A largura deve caber mesmo antes de o ResizeObserver recalcular o gráfico.
    resultado = page.evaluate("""completo => {
        const canvas = document.querySelector('.grafico canvas');
        const caixa = canvas.parentElement.getBoundingClientRect();
        const r = canvas.getBoundingClientRect();
        const c = Chart.getChart(canvas);
        const area = c.chartArea;
        const testes = {
            pagina: document.documentElement.scrollWidth <= window.innerWidth,
            largura: r.width > 0 && r.left >= caixa.left && r.right <= caixa.right,
            limites: caixa.left >= 0 && caixa.right <= window.innerWidth
        };
        if (completo) Object.assign(testes, {
            altura: r.height > 0 && r.top >= caixa.top && r.bottom <= caixa.bottom,
            pixels: canvas.width === Math.floor(c.width * devicePixelRatio)
                && canvas.height === Math.floor(c.height * devicePixelRatio),
            tamanho: Math.abs(c.width - caixa.width) < 1 && Math.abs(c.height - caixa.height) < 1,
            area: area.width > 0 && area.height > 0,
            legenda: c.legend.legendHitBoxes.length === c.data.datasets.length
                && c.legend.legendHitBoxes.every(b => b.left >= 0 && b.top >= 0
                    && b.left + b.width <= c.width && b.top + b.height <= c.height),
            eixos: ['x','y','y1'].every(nome => {
                const eixo = c.scales[nome];
                return eixo && eixo.left >= 0 && eixo.right <= c.width
                    && eixo.top >= 0 && eixo.bottom <= c.height;
            })
        });
        return {falhas: Object.keys(testes).filter(k => !testes[k]),
                tela: innerWidth, caixa: [caixa.width,caixa.height],
                canvas: [r.width,r.height], grafico: [c.width,c.height]};
    }""", completo)
    assert not resultado["falhas"], resultado


def conferir_interacao(page):
    assert page.evaluate("""() => {
        const c = Chart.getChart('grafico-evolucao');
        const meta = c.data.datasets[2];
        if (!meta.borderDash.length || meta.data.length !== 2 || !c.isDatasetVisible(2)) return false;
        const ponto = c.getDatasetMeta(0).data[0];
        c.tooltip.setActiveElements([{datasetIndex:0, index:0}], {x:ponto.x, y:ponto.y});
        const ok = c.tooltip.getActiveElements().length === 1 && c.tooltip.body.length > 0;
        c.tooltip.setActiveElements([], {x:0, y:0});
        return ok;
    }""")


def verificar(page, raiz, base, cliente):
    erros = []
    page.set_default_timeout(60000)
    page.on("pageerror", lambda e: erros.append(str(e)))
    page.on("console", lambda m: erros.append(m.text) if m.type == "error" else None)

    def visitar(url, status=200):
        resposta = page.goto(raiz + url)
        assert resposta.status == status, (url, resposta.status)
        painel = url == "/dashboard"
        if painel:
            conferir_grafico(page, completo=False)
        for largura, altura in TELAS + (TRANSICOES if painel else []):
            page.set_viewport_size({"width": largura, "height": altura})
            if painel:
                conferir_grafico(page, completo=False)
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            if painel:
                conferir_grafico(page)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (url, largura)
            assert not page.evaluate("""() => [...document.querySelectorAll('h1,h2,button,summary,nav a')]
                .some(el => el.clientWidth && el.scrollWidth > el.clientWidth + 2)"""), (url, largura, "texto")
            assert not page.evaluate("""() => [...document.querySelectorAll('a[href^="#"]')]
                .some(a => !document.getElementById(a.hash.slice(1)))"""), url

    for rota in ("/", "/sobre", "/register", "/login"):
        visitar(rota)
    page.keyboard.press("Tab")
    page.go_back()
    page.go_forward()
    page.fill("[name=email]", "a@example.org")
    page.fill("#senha", "senha-segura-1")
    page.click(".olho")
    assert page.get_attribute("#senha", "type") == "text"
    page.focus("#senha")
    page.evaluate("""() => {
        const e = new KeyboardEvent('keydown', {bubbles:true})
        Object.defineProperty(e,'getModifierState',{value:()=>true})
        document.activeElement.dispatchEvent(e)
    }""")
    assert page.is_visible("#caps")
    page.click("main button[type=submit]")
    page.wait_for_url(raiz + "/")
    visitar("/dashboard")
    assert page.evaluate("Chart.getChart('grafico-evolucao').data.datasets.length") == 3
    conferir_interacao(page)
    page.reload()
    conferir_grafico(page, completo=False)
    page.goto(raiz + "/sobre")
    page.go_back()
    conferir_grafico(page, completo=False)
    page.click('[data-p=diario]')
    assert page.is_visible("#grafico-vazio")
    page.click('[data-p=mensal]')
    assert not page.is_visible("#grafico-vazio")
    conferir_grafico(page)
    conferir_interacao(page)
    page.fill("#busca", "ausente")
    assert page.locator(".item:visible").count() == 0
    page.fill("#busca", "")
    assert page.locator(".item:visible").count() == 2
    page.locator(".item img").first.scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('.item img').naturalWidth > 0")
    with page.expect_download() as download:
        page.click("[download]")
    assert len(download.value.path().read_text().splitlines()) == 3
    assert "1 dia com registro" in page.inner_text("main")
    with download.value.path().open(encoding="utf-8-sig") as arquivo:
        assert arquivo.readline().strip() == "data_registro;peso;imc;percentual_gordura"
    # O segundo envio é impedido mesmo no caso de um clique repetido.
    assert page.evaluate("""() => {
        const form = document.querySelector('.form-meta')
        const enviar = () => form.dispatchEvent(new Event('submit', {cancelable:true}))
        return enviar() && !enviar()
    }""")
    usuarios = base.db.dump("usuarios")
    uid = next(k for k, u in usuarios.items() if u["email"] == "a@example.org")
    usuarios[uid].update(nome="Á" * 120, email="a" * 60 + "@" + "b" * 60 + ".example.org")
    for i in range(35):
        chave = f"exemplo{i}"
        usuarios[chave] = dict(usuarios[uid], user_id=chave, role="user", email=f"teste{i}@example.org")
    visitar("/perfil")
    visitar("/admin/dashboard")
    page.fill("#busca-usuarios", "b@example.org")
    assert page.locator("tbody tr:visible").count() == 1
    visitar(f"/admin/usuario/{uid}/editar")
    for i in range(20):
        tamanho = (64, 340) if i % 2 else (340, 64)
        base.medicao(cliente, obs="A" * 300, foto=png_bytes(tamanho=tamanho))
    visitar("/dashboard")
    assert page.locator(".item").count() == 22
    assert not erros, erros
    visitar("/dashboard")
    page.route("**/midia/**", lambda route: route.fulfill(status=200, body="invalida", content_type="image/png"))
    page.reload()
    page.locator(".item img").first.scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('.item img').src.endsWith('default_avatar.png')")


    historico = base.db.dump("historico_medidas")
    ultimo = next(iter(historico.values()))
    historico.clear()
    base.db.dump("metas").clear()
    visitar("/dashboard")
    assert page.locator(".item").count() == 0

    historico[ultimo["historico_id"]] = ultimo
    visitar("/dashboard")
    assert page.locator(".item").count() == 1

    # Respostas de erro esperadas geram avisos de rede no Chromium.
    visitar("/pagina-inexistente", 404)
    usuarios[uid]["role"] = "user"
    visitar("/admin/dashboard", 403)
    assert page.locator("nav a[href='/admin/dashboard']").count() == 0


def executar():
    base = Base()
    base.setUp()
    c = base.novo_cliente()
    for email in ("a@example.org", "b@example.org"):
        base.cadastrar(c, email)
    base.entrar(c, "a@example.org")
    for peso in ("71", "72"):
        base.medicao(c, peso=peso, foto=png_bytes())
    base.post(c, "/metas", tipo="peso", valor_alvo="72", titulo="Exemplo")
    servidor = make_server("127.0.0.1", 0, base.app)
    Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            verificar(browser.new_page(), f"http://127.0.0.1:{servidor.server_port}", base, c)
            browser.close()
        print("Chromium OK")
    finally:
        servidor.shutdown()
        base.tearDown()
        base.doCleanups()


if __name__ == "__main__":
    executar()

// Driver del ensayo general de un comando (hallazgo 10, revisión PR #55).
//
// Corre el userscript REAL (dist + shim) dentro de jsdom contra el mock
// de DSpace ya levantado por scripts/e2e_ficha_deposito.sh, con el buzón
// de la API real detrás del proxy del mock:
//
//   1. Carga /mock/submit → el userscript auto-rellena el formulario.
//   2. Verifica los campos clave (título, autor, DNI, "Acceso abierto").
//   3. Pulsa Depositar → el userscript registra el timestamp.
//   4. Carga /items/<uuid> con el localStorage de la sesión → aparece el
//      panel de confirmación y el operador pulsa "Confirmar depósito
//      archivado".
//   5. Verifica GET /deposito en la API real (handle + timestamp + atestación).
//
// Protocolo 2: el depósito NO se reporta solo. Antes de confirmar, el
// driver comprueba que GET /deposito sigue vacío.
//
// Sin Playwright: jsdom + fetch real del driver bastan porque el shim
// delega el buzón al proxy same-origin del mock.

const fs = require("fs");
const path = require("path");
const { JSDOM, VirtualConsole } = require("jsdom");

const MOCK = process.env.MOCK_URL || "http://127.0.0.1:8080";
const API = process.env.API_URL || "http://127.0.0.1:8000";
const RAIZ = path.join(__dirname, "..");

const SHIM = fs.readFileSync(path.join(RAIZ, "dev", "shim-gm.js"), "utf8");
const USERSCRIPT = fs.readFileSync(
	path.join(RAIZ, "dist", "vistobueno-dspace-fill.user.js"),
	"utf8"
);

const dormir = (ms) => new Promise((r) => setTimeout(r, ms));

// Lectura defensiva del envío en curso: un registro a medio escribir
// no debe tumbar el ensayo.
function leerEnvio(dom) {
	try {
		return JSON.parse(dom.window.localStorage.getItem("vb:vb_envio") || "null");
	} catch (e) {
		return null;
	}
}

async function esperar(condicion, msTotal, mensaje) {
	const inicio = Date.now();
	while (Date.now() - inicio < msTotal) {
		// await: la condición puede ser síncrona o async (sin el await,
		// una promesa se evaluaría como truthy antes de resolverse).
		if (await condicion()) return;
		await dormir(150);
	}
	throw new Error("❌ " + mensaje);
}

// jsdom no implementa la navegación entre páginas (location.href). El mock
// navega al ítem al pulsar Depositar, así que ese error es esperado y no
// dice nada del userscript: se filtra para no ensuciar la salida verde del
// ensayo. Los demás errores de jsdom sí se muestran.
function consolaVirtual() {
	const vc = new VirtualConsole();
	vc.sendTo(console, { omitJSDOMErrors: true });
	vc.on("jsdomError", (error) => {
		const mensaje = (error && error.message) || String(error);
		if (/Not implemented: navigation/.test(mensaje)) return;
		console.error("[jsdom]", mensaje);
	});
	return vc;
}

async function nuevaPagina(ruta) {
	const respuesta = await fetch(MOCK + ruta);
	if (!respuesta.ok) {
		throw new Error("❌ el mock no sirvió " + ruta + " (HTTP " + respuesta.status + ")");
	}
	const dom = new JSDOM(await respuesta.text(), {
		url: MOCK + ruta,
		runScripts: "dangerously", // el JS vanilla del mock (filas, combobox, Depositar)
		pretendToBeVisual: true,
		virtualConsole: consolaVirtual(),
		// El fetch se inyecta ANTES de que corran los scripts de la
		// página: jsdom no implementa fetch y el mock lo usa para
		// publicar el título y los autores del ítem.
		beforeParse(window) {
			window.fetch = (url, opciones) =>
				fetch(new URL(url, MOCK + ruta).href, opciones);
		},
	});
	// El shim usa fetch relativo: se resuelve contra el mock (el proxy
	// /api-proxy del mock habla con la API real — la invariante sin-CORS
	// de la API queda intacta).
	dom.window.fetch = (url, opciones) =>
		fetch(new URL(url, MOCK + ruta).href, opciones);
	return dom;
}

function ejecutarUserscript(dom) {
	dom.window.eval(SHIM);
	dom.window.eval(USERSCRIPT);
}

function migrarLocalStorage(origen, destino) {
	// El envío en curso (título + timestamp) vive en localStorage: en un
	// navegador sobrevive la navegación; entre páginas de jsdom hay que
	// llevarlo a mano.
	for (let i = 0; i < origen.length; i++) {
		const clave = origen.key(i);
		if (clave && clave.startsWith("vb:")) {
			destino.setItem(clave, origen.getItem(clave));
		}
	}
}

async function leerFichaBuzon() {
	// La ficha que el API publicó (la extraída del DOC bueno): el ensayo
	// compara contra ella, no contra valores escritos a mano.
	const respuesta = await fetch(API + "/ficha-pendiente");
	if (!respuesta.ok) {
		throw new Error("❌ el buzón no devolvió la ficha (HTTP " + respuesta.status + ")");
	}
	const sobre = await respuesta.json();
	return sobre.ficha || {};
}

(async () => {
	// --- 1. Formulario: auto-relleno ---
	const dom = await nuevaPagina("/mock/submit");
	ejecutarUserscript(dom);
	const doc = dom.window.document;

	await esperar(
		() => (doc.querySelector('input[name="dc.title"]') || {}).value !== "",
		10000,
		"el formulario no se rellenó: ¿publicaste la ficha en el buzón?"
	);

	const titulo = doc.querySelector('input[name="dc.title"]').value;
	const autor = doc.querySelector('input[name="dc.contributor.author"]').value;
	const dniTipo = (doc.querySelector('select[name="renati.author_QUALDROP_METADATA"]') || {}).value || "";
	const dniValor = (doc.querySelector('input[name="renati.author_QUALDROP_VALUE"]') || {}).value;
	const derechos = (doc.getElementById("dc_rights") || {}).value;
	const orcidAsesor = doc.querySelector('input[name="renati.advisor.orcid"]').value;

	// Campos con idioma por fila (resumen, palabras clave) y el índice.
	const idiomaDe = (el) => {
		const fila = el.closest(".form-row");
		const select = fila ? fila.querySelector("div.col-xs-2 select") : null;
		return select ? select.value : "";
	};
	const filasResumen = Array.from(doc.querySelectorAll('textarea[name="dc.description.abstract"]'));
	const textosResumen = filasResumen.map((el) => el.value);
	const idiomasResumen = filasResumen.map(idiomaDe);
	const filasPalabras = Array.from(doc.querySelectorAll('input[name="dc.subject"]'));
	const palabras = filasPalabras.map((el) => el.value);
	const idiomasPalabras = filasPalabras.map(idiomaDe);
	const campoIndice = doc.querySelector('textarea[name="dc.description.tableofcontents"]');
	const indice = campoIndice ? campoIndice.value : "";
	const idiomaTitulo = idiomaDe(doc.querySelector('input[name="dc.title"]'));
	const idiomaDelIndice = idiomaDe(campoIndice);

	// Lo esperado sale de la ficha del buzón: el resumen y las palabras
	// clave pueden venir solo en español o en ambos idiomas.
	const ficha = await leerFichaBuzon();
	const valorDe = (campo) => {
		const item = (ficha.extraidos || []).find((e) => e.campo === campo);
		return item ? item.valor : null;
	};
	const resumenEs = valorDe("dc.description.abstract");
	const resumenEn = valorDe("dc.description.abstract.en");
	// Las palabras clave pueden venir como lista o como texto con un valor
	// por línea (así vuelve si el operador las editó en la pantalla).
	const comoLista = (valor) => {
		if (Array.isArray(valor)) return valor;
		if (typeof valor === "string" && valor.trim()) {
			return valor
				.split("\n")
				.map((v) => v.trim())
				.filter(Boolean);
		}
		return [];
	};
	const palabrasEs = comoLista(valorDe("dc.subject"));
	const palabrasEn = comoLista(valorDe("dc.subject.en"));
	const indiceEsperado = valorDe("dc.description.tableofcontents");

	const resumenEsperado = [];
	const idiomasResumenEsperados = [];
	if (resumenEs) {
		resumenEsperado.push(String(resumenEs).trim());
		idiomasResumenEsperados.push("spa");
	}
	if (resumenEn) {
		resumenEsperado.push(String(resumenEn).trim());
		idiomasResumenEsperados.push("eng");
	}
	const palabrasEsperadas = palabrasEs.concat(palabrasEn);
	const idiomasPalabrasEsperados = palabrasEs
		.map(function () {
			return "spa";
		})
		.concat(
			palabrasEn.map(function () {
				return "eng";
			})
		);

	const espera = {
		titulo: "Estrategias lúdicas",
		autor: "Ana María Pérez García",
		dniTipo: "renati.author.dni",
		dniValor: "12345678",
		derechos: "Acceso abierto",
	};
	const fallas = [];
	if (!titulo.includes(espera.titulo)) fallas.push("título");
	if (autor !== espera.autor) fallas.push("autor");
	if (!dniTipo.endsWith(espera.dniTipo)) fallas.push("DNI (tipo)");
	if (dniValor !== espera.dniValor) fallas.push("DNI (número)");
	if (derechos !== espera.derechos) fallas.push("Acceso abierto (fix dc.rights)");
	if (orcidAsesor !== "0000-0002-1694-233X") fallas.push("ORCID del asesor");
	if (idiomaTitulo !== "spa") fallas.push("idioma del título");
	if (textosResumen.join("␟") !== resumenEsperado.join("␟")) fallas.push("resumen");
	if (idiomasResumen.join(",") !== idiomasResumenEsperados.join(",")) fallas.push("idiomas del resumen");
	if (palabras.join("␟") !== palabrasEsperadas.join("␟")) fallas.push("palabras clave");
	if (idiomasPalabras.join(",") !== idiomasPalabrasEsperados.join(",")) {
		fallas.push("idiomas de las palabras clave");
	}
	if (indice !== String(indiceEsperado || "").trim()) fallas.push("índice de contenidos");
	if (idiomaDelIndice !== "spa") fallas.push("idioma del índice");
	if (fallas.length) {
		throw new Error("❌ campos sin llenar o incorrectos: " + fallas.join(", "));
	}
	console.log("  ✅ relleno: título, autor, DNI, ORCID del asesor y 'Acceso abierto'");
	console.log("  ✅ resumen y palabras clave con su idioma por fila (" + idiomasResumen.join(", ") + ")");
	console.log("  ✅ índice de contenidos en su textarea (idioma español)");

	// --- 2. Depositar: timestamp ---
	// Precondición: el wrapper guarda el envío en curso cuando termina de
	// rellenar (microtask). Esperarla: el clic no debe ganarle a la cola.
	await esperar(
		() => dom.window.localStorage.getItem("vb:vb_envio") !== null,
		5000,
		"el envío en curso nunca quedó registrado tras el relleno"
	);
	doc.getElementById("deposit").click();
	await dormir(400);
	const envio = JSON.parse(dom.window.localStorage.getItem("vb:vb_envio") || "null");
	if (!envio || !envio.timestamp) {
		throw new Error("❌ el clic en Depositar no registró el timestamp");
	}
	if (!envio.tramite_id) {
		throw new Error("❌ el envío en curso no guardó el tramite_id");
	}
	console.log("  ✅ timestamp del clic en Depositar:", envio.timestamp);
	console.log("  ✅ trámite del envío en curso:", envio.tramite_id);

	// --- 3. Hallazgo 12: el botón flotante debe ser usable en una
	// SEGUNDA carga de página (el fail-closed anterior lo ocultaba si
	// el buzón cambió entre cargas). La ficha sigue en el buzón
	// (última gana): el botón debe mostrar el título y rellenar al
	// pulsarlo — el caso del operador que abre otra pestaña después.
	const domTarde = await nuevaPagina("/mock/submit");
	migrarLocalStorage(dom.window.localStorage, domTarde.window.localStorage);
	ejecutarUserscript(domTarde);
	const docTarde = domTarde.window.document;

	await esperar(
		() => docTarde.getElementById("vb-boton") !== null,
		5000,
		"el botón flotante no apareció en la segunda página (hallazgo 12)"
	);
	const textoBoton = docTarde.getElementById("vb-boton").textContent;
	if (!textoBoton.includes("Rellenar")) {
		throw new Error("❌ el botón flotante no dice 'Rellenar': " + textoBoton);
	}
	console.log("  ✅ botón flotante en la segunda página:", textoBoton.slice(0, 60));

	// Pulsar el botón: debe re-consultar el buzón y rellenar. Se limpia
	// el título antes del clic para que la espera dependa del clic y no
	// del auto-relleno que ya ocurrió (la ficha sigue en el buzón).
	docTarde.querySelector('input[name="dc.title"]').value = "";
	docTarde.getElementById("vb-boton").click();
	await esperar(
		() => (docTarde.querySelector('input[name="dc.title"]') || {}).value !== "",
		5000,
		"el botón flotante no rellenó el formulario al pulsarlo (hallazgo 12)"
	);
	console.log("  ✅ relleno tras pulsar el botón en la segunda página (hallazgo 12 cerrado)");

	// --- 4. Re-llenado: no pisa lo que corrigió el operador (PR #71, b1) ---
	// Con el título ya coincidente, un nuevo "Rellenar" NO debe tocar los
	// campos: el operador corrigió el asesor a mano y ese cambio se queda.
	const asesorEditado = "Mag. Asesor Corregido A Mano";
	const inputAsesor = docTarde.querySelector('input[name="dc.contributor.advisor"]');
	inputAsesor.value = asesorEditado;
	const timestampPrevio = JSON.parse(
		domTarde.window.localStorage.getItem("vb:vb_envio") || "null"
	);
	docTarde.getElementById("vb-boton").click();
	await dormir(600);
	const asesorFinal = docTarde.querySelector('input[name="dc.contributor.advisor"]').value;
	if (asesorFinal !== asesorEditado) {
		throw new Error("❌ el re-llenado pisó la edición del operador: " + asesorFinal);
	}
	const envioTarde = JSON.parse(domTarde.window.localStorage.getItem("vb:vb_envio") || "null");
	if (!envioTarde || envioTarde.timestamp !== (timestampPrevio && timestampPrevio.timestamp)) {
		throw new Error("❌ el re-llenado borró el timestamp del clic en Depositar");
	}
	console.log("  ✅ re-llenado: conserva la edición del operador y el timestamp");

	// --- 5. Página del ítem: confirmación explícita del operador ---
	const domItem = await nuevaPagina("/items/mock-uuid-1");
	migrarLocalStorage(dom.window.localStorage, domItem.window.localStorage);
	const envioMigrado = domItem.window.localStorage.getItem("vb:vb_envio");
	if (!envioMigrado) {
		throw new Error("❌ el envío en curso no migró a la página del ítem (localStorage)");
	}
	ejecutarUserscript(domItem);

	// Protocolo 2: con la página del ítem abierta, el depósito sigue SIN
	// reportarse hasta que el operador confirma.
	const antes = await fetch(API + "/deposito");
	if (antes.status === 200) {
		throw new Error("❌ el userscript reportó el depósito sin confirmación del operador");
	}

	await esperar(
		() => {
			const boton = domItem.window.document.getElementById("vb-confirmar");
			return boton && !boton.disabled;
		},
		20000,
		"el panel de confirmación no apareció (o el botón quedó deshabilitado) en la página del ítem"
	);
	const panel = domItem.window.document.getElementById("vb-panel");
	if (!/handle\.net/.test(panel.textContent)) {
		throw new Error("❌ el panel no muestra el handle del ítem: " + panel.textContent.slice(0, 120));
	}
	domItem.window.document.getElementById("vb-confirmar").click();

	await esperar(
		async () => {
			const r = await fetch(API + "/deposito");
			return r.status === 200;
		},
		10000,
		"la confirmación del operador no llegó al buzón (GET /deposito vacío)"
	);

	const respuesta = await fetch(API + "/deposito");
	const deposito = await respuesta.json();
	if (!deposito.handle || !deposito.handle.includes("hdl.handle.net")) {
		throw new Error("❌ el handle reportado no parece handle: " + deposito.handle);
	}
	if (!deposito.timestamp) {
		throw new Error("❌ el depósito llegó sin timestamp");
	}
	if (deposito.tramite_id !== envio.tramite_id) {
		throw new Error(
			"❌ el depósito no lleva el trámite del envío: " +
				deposito.tramite_id +
				" ≠ " +
				envio.tramite_id
		);
	}
	const tramite = await (await fetch(API + "/tramite")).json();
	const tituloCanonico = ((tramite.ficha || {}).extraidos || [])
		.filter((e) => e.campo === "dc.title")
		.map((e) => String(e.valor || ""))
		.join(" ");
	const tituloObservado = String(deposito.titulo_observado || "");
	if (!tituloObservado || tituloObservado !== tituloCanonico.trim()) {
		throw new Error(
			"❌ el título observado no corresponde a la ficha: " +
				tituloObservado +
				" ≠ " +
				tituloCanonico
		);
	}
	console.log("  ✅ handle confirmado por el operador:", deposito.handle);
	console.log("  ✅ timestamp (hora del clic en Depositar):", deposito.timestamp);
	console.log("  ✅ título observado:", tituloObservado);

	// --- 6. Dos autores: el "+" real agrega la fila y la llena (PR #71, M5) ---
	// Se publica una ficha con dos autores (botón del mock) y se carga una
	// página nueva: el formulario debe quedar con DOS autores y DOS DNIs.
	const domDos = await nuevaPagina("/mock/submit");
	const docDos = domDos.window.document;
	await esperar(
		() => docDos.getElementById("btn-publicar-ficha-dos") !== null,
		5000,
		"el mock no sirvió el botón de ficha con dos autores"
	);
	docDos.getElementById("btn-publicar-ficha-dos").click();
	const reemplazar = docDos.getElementById("btn-reemplazar-ficha");
	await esperar(() => !reemplazar.hidden, 5000, "el buzón no protegió el depósito anterior");
	const retenido = await (await fetch(API + "/deposito")).json();
	if (retenido.tramite_id !== deposito.tramite_id) {
		throw new Error("❌ se reemplazó el depósito antes de autorizarlo");
	}
	reemplazar.click();
	console.log("  ✅ el trámite archivado solo se reemplaza tras una autorización explícita");
	// El trámite de dos autores es un trámite NUEVO: el clic en
	// Depositar solo lleva hora si el envío en curso es el de este
	// trámite (US-07). Se guarda el tramite_id para esperar el registro
	// correcto: el localStorage todavía trae el envío del trámite
	// anterior.
	let tramiteDos = null;
	await esperar(
		async () => {
			const r = await fetch(MOCK + "/api-proxy/ficha-pendiente");
			if (r.status !== 200) return false;
			const sobre = await r.json();
			const ficha = sobre.ficha || {};
			const autores = (ficha.extraidos || []).find((e) => e.campo === "dc.contributor.author");
			if (!autores || !Array.isArray(autores.valor) || autores.valor.length !== 2) return false;
			tramiteDos = sobre.tramite_id || null;
			return true;
		},
		8000,
		"la ficha de dos autores nunca llegó al buzón"
	);
	if (!tramiteDos) {
		throw new Error("❌ la ficha de dos autores llegó al buzón sin tramite_id");
	}

	const domDos2 = await nuevaPagina("/mock/submit");
	ejecutarUserscript(domDos2);
	const docDos2 = domDos2.window.document;
	await esperar(
		() => docDos2.querySelectorAll('input[name="dc.contributor.author"]').length >= 2,
		10000,
		"el botón + no agregó la segunda fila de autor"
	);
	await esperar(
		() =>
			Array.from(docDos2.querySelectorAll('input[name="dc.contributor.author"]')).every(
				(el) => el.value !== ""
			),
		10000,
		"las filas de autor quedaron vacías"
	);
	const autoresDos = Array.from(
		docDos2.querySelectorAll('input[name="dc.contributor.author"]')
	).map((el) => el.value);
	const esperadoAutores = ["Ana María Pérez García", "Luis Alberto Ramírez Vega"];
	if (JSON.stringify(autoresDos) !== JSON.stringify(esperadoAutores)) {
		throw new Error("❌ autores con dos filas: " + JSON.stringify(autoresDos));
	}
	await esperar(
		() =>
			Array.from(docDos2.querySelectorAll('input[name="renati.author_QUALDROP_VALUE"]')).every(
				(el) => el.value !== ""
			) &&
			docDos2.querySelectorAll('input[name="renati.author_QUALDROP_VALUE"]').length >= 2,
		10000,
		"los DNI de los dos autores no quedaron llenos"
	);
	const dnisDos = Array.from(
		docDos2.querySelectorAll('input[name="renati.author_QUALDROP_VALUE"]')
	).map((el) => el.value);
	if (JSON.stringify(dnisDos) !== JSON.stringify(["12345678", "87654321"])) {
		throw new Error("❌ DNI con dos filas: " + JSON.stringify(dnisDos));
	}
	console.log("  ✅ dos autores: el + agregó la fila y los DNI quedaron alineados");

	// --- 7. El handle se confirma para el TRÁMITE vigente ---
	// Publicar una ficha nueva invalida el depósito anterior (contrato
	// v1.14.0). El papeleo necesita un depósito confirmado del trámite
	// actual: por eso el clic en Depositar y la confirmación se repiten
	// con la ficha de dos autores.
	//
	// El registro del envío se escribe cuando el relleno termina
	// (microtask). El clic no puede ganarle a esa cola: si se adelanta,
	// el localStorage todavía trae el envío del trámite ANTERIOR y el
	// timestamp no se registra (fallo intermitente).
	await esperar(
		() => {
			const registro = leerEnvio(domDos2);
			return registro && registro.tramite_id === tramiteDos;
		},
		5000,
		"el envío en curso del trámite de dos autores nunca quedó registrado"
	);
	docDos2.getElementById("deposit").click();
	await dormir(400);
	const envioDos = leerEnvio(domDos2);
	if (!envioDos || !envioDos.timestamp) {
		throw new Error("❌ el clic en Depositar no registró el timestamp del trámite de dos autores");
	}

	const domItemDos = await nuevaPagina("/items/mock-uuid-2");
	migrarLocalStorage(domDos2.window.localStorage, domItemDos.window.localStorage);
	const docItemDos = domItemDos.window.document;
	await esperar(() => docItemDos.querySelector('meta[name="citation_title"]'), 5000,
		"el ítem de dos autores no publicó el título");
	const metaTitulo = docItemDos.querySelector('meta[name="citation_title"]');
	const tituloArchivado = metaTitulo.content + " (edición revisada)";
	metaTitulo.content = tituloArchivado;
	ejecutarUserscript(domItemDos);
	await esperar(() => docItemDos.getElementById("vb-inconsistencia"), 5000,
		"el panel no ofreció reportar la diferencia de título");
	if (!docItemDos.getElementById("vb-confirmar").disabled) {
		throw new Error("❌ el panel permitió confirmar un título diferente");
	}
	docItemDos.getElementById("vb-inconsistencia").click();
	let observado;
	await esperar(async () => {
		observado = await (await fetch(API + "/tramite")).json();
		return observado.item_pendiente && !observado.deposito && observado.inconsistencia;
	}, 5000, "la diferencia no quedó registrada antes de confirmar");
	if (observado.item_pendiente.timestamp !== envioDos.timestamp) {
		throw new Error("❌ la inconsistencia perdió la hora del clic en Depositar");
	}
	observado.ficha.extraidos.find((campo) => campo.campo === "dc.title").valor = tituloArchivado;
	const correccion = await fetch(API + "/ficha-pendiente/reconciliar", {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({
			tramite_id: tramiteDos,
			revision_esperada: observado.revision,
			handle: observado.item_pendiente.handle,
			ficha: observado.ficha,
			motivo: "El título archivado es el correcto",
		}),
	});
	if (!correccion.ok) throw new Error("❌ la conciliación devolvió HTTP " + correccion.status);
	domItemDos.window.dispatchEvent(new domItemDos.window.Event("focus"));
	await esperar(
		() => {
			const boton = domItemDos.window.document.getElementById("vb-confirmar");
			return boton && !boton.disabled;
		},
		20000,
		"el panel de confirmación no apareció para el trámite de dos autores"
	);
	domItemDos.window.document.getElementById("vb-confirmar").click();
	await esperar(
		async () => {
			const r = await fetch(API + "/deposito");
			if (r.status !== 200) return false;
			const d = await r.json();
			return d.tramite_id === envioDos.tramite_id;
		},
		10000,
		"el depósito no se confirmó para el trámite vigente (dos autores)"
	);
	const depositoDos = await (await fetch(API + "/deposito")).json();
	if (depositoDos.handle !== observado.item_pendiente.handle ||
		depositoDos.timestamp !== envioDos.timestamp ||
		depositoDos.revision_confirmada !== observado.revision + 1) {
		throw new Error("❌ la confirmación no conservó el ítem y su hora tras conciliar");
	}
	console.log("  ✅ la diferencia se concilió y confirmó en la misma pestaña y con la hora original");
	console.log("  ✅ depósito confirmado para el trámite vigente:", depositoDos.tramite_id);

	console.log("OK");
	process.exit(0);
})().catch((e) => {
	console.error(e.message || e);
	process.exit(1);
});

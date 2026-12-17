/* Controles reutilizáveis dos formulários de autenticação. */
(() => {
  'use strict';
  for (const controle of document.querySelectorAll('.olho')) {
    const campo = document.getElementById(controle.dataset.alvo);
    if (!campo) continue;
    controle.addEventListener('click', () => {
      const visivel = campo.type === 'password';
      campo.type = visivel ? 'text' : 'password';
      controle.classList.toggle('ativo', visivel);
      controle.setAttribute('aria-pressed', String(visivel));
      controle.setAttribute('aria-label', visivel ? 'Ocultar senha' : 'Mostrar senha');
    });
  }
  const aviso = document.getElementById('caps');
  if (aviso) {
    const campos = new Set(document.querySelectorAll('input[type=password]'));
    let ligado = false;
    function atualizar(evento) {
      if (typeof evento?.getModifierState === 'function') ligado = evento.getModifierState('CapsLock');
      aviso.hidden = !ligado || !campos.has(document.activeElement);
    }
    for (const campo of campos) {
      campo.addEventListener('focus', atualizar);
      campo.addEventListener('blur', () => { aviso.hidden = true; });
    }
    for (const evento of ['keydown', 'keyup', 'pointerdown', 'pointerup', 'mousemove']) {
      document.addEventListener(evento, atualizar);
    }
  }
  for (const formulario of document.querySelectorAll('form')) {
    const botao = formulario.querySelector('button[type=submit]');
    if (!botao) {
      formulario.addEventListener("submit", evento => {
        if (formulario.dataset.enviado) evento.preventDefault();
        formulario.dataset.enviado = "sim";
      });
      window.addEventListener("pageshow", () => delete formulario.dataset.enviado);
      continue;
    }
    const texto = botao.textContent;
    let ocupado = false;
    formulario.addEventListener('submit', evento => {
      if (evento.defaultPrevented) return;
      if (ocupado) { evento.preventDefault(); return; }
      ocupado = true;
      botao.disabled = true;
      botao.textContent = formulario.dataset.submitLabel || 'Enviando…';
      formulario.setAttribute('aria-busy', 'true');
    });
    window.addEventListener('pageshow', () => {
      ocupado = false;
      botao.disabled = false;
      botao.textContent = texto;
      formulario.removeAttribute('aria-busy');
    });
  }
})();

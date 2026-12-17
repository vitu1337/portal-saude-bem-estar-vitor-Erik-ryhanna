(() => {
  const entrada = document.querySelector('#busca-usuarios');
  const tabela = document.querySelector('#tabela-usuarios');
  if (!entrada || !tabela) return;
  function filtrar() {
    const termo = entrada.value.trim().toLocaleLowerCase('pt-BR');
    for (const linha of tabela.querySelectorAll('tbody tr')) {
      linha.hidden = !linha.dataset.busca.includes(termo);
    }
  }
  entrada.addEventListener('input', filtrar);
})();

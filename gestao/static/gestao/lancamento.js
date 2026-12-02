document.addEventListener('DOMContentLoaded', () => {
  const categoria = document.querySelector('[data-categoria-conjunta]');
  const tipo = categoria.form.elements.tipo;
  const valor = categoria.form.elements.valor;
  const partes = [
    categoria.form.elements.valor_dizimo,
    categoria.form.elements.valor_oferta,
  ];
  const opcaoConjunta = Array.from(categoria.options).find(
    (opcao) => opcao.value === categoria.dataset.categoriaConjunta,
  );

  function mostrarCampo(campo, mostrar) {
    campo.closest('.form-field, .form-row').hidden = !mostrar;
    campo.disabled = !mostrar;
  }

  function atualizarCampos() {
    const receita = tipo.value === 'Receita';
    if (!receita && opcaoConjunta.selected) {
      categoria.value = '';
    }
    opcaoConjunta.hidden = !receita;
    opcaoConjunta.disabled = !receita;
    mostrarCampo(valor, !opcaoConjunta.selected);
    valor.required = !opcaoConjunta.selected;
    for (const campo of partes) {
      mostrarCampo(campo, opcaoConjunta.selected);
    }
  }

  tipo.addEventListener('change', atualizarCampos);
  categoria.addEventListener('change', atualizarCampos);
  atualizarCampos();
});

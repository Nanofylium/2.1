/// <reference path="../pb_data/types.d.ts" />
// Só quem entra com a conta do caixa lê e acrescenta. Ninguém altera nem apaga pela API.
migrate((app) => {
  const email = $os.getenv("CAIXA_EMAIL"), senha = $os.getenv("CAIXA_SENHA")
  if (!email || senha.length < 20) {
    throw new Error("Defina CAIXA_EMAIL e CAIXA_SENHA (20 caracteres ou mais) antes de iniciar.")
  }
  const logado = "@request.auth.id != ''"
  const tabela = (nome, maximo) => app.save(new Collection({
    type: "base", name: nome,
    listRule: logado, viewRule: logado, createRule: logado, updateRule: null, deleteRule: null,
    fields: [
      { type: "text", name: "hash", required: true, pattern: "^[0-9a-f]{64}$" },
      { type: "text", name: "dados", required: true, max: maximo },
      { type: "autodate", name: "created", onCreate: true, onUpdate: false },
    ],
    indexes: [`CREATE UNIQUE INDEX idx_${nome}_hash ON ${nome} (hash)`, `CREATE INDEX idx_${nome}_created ON ${nome} (created)`],
  }))
  tabela("registros", 3000000)
  tabela("fotos", 8000000)

  // A coleção padrão deixa qualquer um se cadastrar. Aqui, não.
  const contas = app.findCollectionByNameOrId("users")
  contas.listRule = contas.viewRule = contas.createRule = contas.updateRule = contas.deleteRule = null
  contas.oauth2.enabled = false
  app.save(contas)
  const conta = new Record(contas)
  conta.set("email", email)
  conta.set("password", senha)
  conta.set("verified", true)
  app.save(conta)

  // Dentro do CaixaAJ ninguém usa a página de administração. Sem administrador, o PocketBase abriria o navegador.
  if ($os.getenv("CAIXA_LOCAL")) {
    const admin = new Record(app.findCollectionByNameOrId("_superusers"))
    admin.set("email", "ninguem@aj.local")
    admin.set("password", $security.randomString(60))
    app.save(admin)
  }
}, (app) => {
  throw new Error("Esta migração não pode ser desfeita, para não apagar o histórico.")
})

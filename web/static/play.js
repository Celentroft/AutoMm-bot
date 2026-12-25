// A deal to play with. The server draws the real cards of the bot, this file only says which one comes next.
// Nothing that is typed as a wallet address leaves the page.
const play = document.querySelector(".play")
const [slot, ping, secret, hint, next, again, room, dialog] =
  [".slot", ".ping", ".secret", ".hint", ".next", ".again", ".room", "dialog"].map((name) => play.querySelector(name))
const first = { step: "panel", role: "sender", item: "", price: "", coin: "", ok: "", reason: "" }
const GOT_IT = "Your item arrived? Click <b>I got my item</b>. Or open a <b>Dispute</b>, to see what happens when it goes wrong."
let deal = { ...first }, timer, turn = 0

// What to read at each step, the button for what happens outside of Discord, and what mina does alone after some time
const steps = {
  panel: () => ({ text: "This message sits in a channel of your server. Somebody wants to trade: click <b>Start MiddleMan</b>." }),
  roles: () => {
    if (deal.ok) return { text: "mina reads the deal too...", wait: [1500, { step: "awaiting" }] }
    const ready = !slot.querySelector("[data-do=confirm]").disabled
    return { text: ready ? "Read the card, then click <b>Confirm</b>. You can also swap the roles." : "Pick the coin, and its network if there are several." }
  },
  awaiting: () => youPay()
    ? { text: "Here you would pay with your wallet, from the QR code. For this one, a button is enough.", button: ["Pay with nothing", { step: "detected" }] }
    : { text: "mina pays from their wallet...", wait: [2200, { step: "detected" }] },
  detected: () => ({ text: "The bot saw the payment. It waits for the network, so nobody delivers too early.", wait: [2800, { step: "funded" }] }),
  funded: () => youPay()
    ? { text: `<b>Locked.</b> mina sees that the money is there, and delivers. ${GOT_IT}` }
    : { text: "<b>Locked.</b> The money is there, you can deliver without fear.", button: ["Deliver the item", { step: "releasing" }] },
  disputed: () => ({ text: "Nobody can touch the money. The staff of your server reads the ticket and decides. Be the staff: pick one." }),
  releasing: () => youPay()
    ? { text: "mina types their own address...", wait: [2200, { step: "completed" }] }
    : { text: "mina got the item. Click <b>Enter my address</b> to get paid." },
  refunding: () => youPay()
    ? { text: "The money comes back to you. Click <b>Enter my address</b>." }
    : { text: "mina types their own address...", wait: [2200, { step: "refunded" }] },
  completed: () => ({ text: "Done. The bot kept nothing for itself, the fees are the ones of the network and of the payment company.", end: true }),
  refunded: () => ({ text: "The sender has the money again, minus the fees.", end: true }),
  cancelled: () => ({ text: "Cancelled before the payment, so there is nothing to give back.", end: true })
}

const youPay = () => deal.role === "sender"
const other = () => (youPay() ? "receiver" : "sender")

function guide() {
  clearTimeout(timer)
  const { text, button, wait, end } = steps[deal.step]()
  hint.innerHTML = text
  next.hidden = !button
  if (button) {
    next.textContent = button[0]
    next.onclick = () => show(button[1])
  }
  again.hidden = deal.step === "panel"
  again.className = end ? "button small again" : "link again"
  room.textContent = deal.step === "panel" ? "middleman" : "you-mm"
  if (wait) timer = setTimeout(() => show(wait[1]), wait[0])
}

// Asks for the card of a step. Gives back what is wrong, if the bot would refuse it
async function show(changes, focus) {
  clearTimeout(timer)
  const mine = ++turn, wanted = { ...deal, ...changes }
  let answer, html
  try {
    answer = await fetch(`/try?${new URLSearchParams(wanted)}`)
    html = await answer.text()
  } catch {
    return "The site does not answer. Try again in a minute."
  }
  if (mine !== turn) return
  if (!answer.ok) {
    guide()
    return answer.status === 400 ? html : "Something broke on our side. Try again in a minute."
  }
  const moved = wanted.step !== deal.step, hadFocus = slot.contains(document.activeElement)
  deal = wanted
  const drawn = document.createElement("template")
  drawn.innerHTML = html
  ping.replaceChildren(...(drawn.content.querySelector(".news")?.childNodes ?? []))
  drawn.content.querySelector(".news")?.remove()
  slot.classList.toggle("moved", moved)       // the card only slides in for a new step, not for each choice
  slot.replaceChildren(drawn.content)
  slot.querySelectorAll("[data-time]").forEach((e) => {
    e.textContent = new Date(e.dataset.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
  })
  secret.hidden = true
  guide()
  if (hadFocus) (slot.querySelector(`[data-do="${focus}"]`) ?? slot).focus({ preventScroll: true })
  if (moved && slot.getBoundingClientRect().top < 80) play.querySelector(".window").scrollIntoView({ block: "start" })
}

// The answers that only the person who clicked can see
function say(html) {
  secret.querySelector("div").innerHTML = html
  secret.hidden = false
  secret.scrollIntoView({ block: "nearest" })
}

const refused = async (changes, focus) => {
  const problem = await show(changes, focus)
  if (problem) say(problem)
}

// A form of Discord: a title, a text, fields as [name, label, value], and what to do with the answers
function ask(title, text, fields, send) {
  clearTimeout(timer)         // nothing moves behind an open form
  dialog.querySelector("h3").textContent = title
  dialog.querySelector(".about").textContent = text
  dialog.querySelector(".wrong").hidden = true
  dialog.querySelector(".fields").replaceChildren(...fields.map(([name, label, value, choices]) => {
    const field = document.createElement(choices ? "fieldset" : "label")
    const title = document.createElement(choices ? "legend" : "span")
    title.textContent = label
    field.append(title)
    for (const [key, words] of choices ?? [[value]]) {
      const input = Object.assign(document.createElement("input"), { name, required: true, value: key, maxLength: 100 })
      if (!choices) {
        field.append(input)
        continue
      }
      input.type = "radio"
      input.checked = key === value
      const line = document.createElement("label")
      line.append(input, words)
      field.append(line)
    }
    return field
  }))
  dialog.querySelector("form").onsubmit = async (e) => {
    e.preventDefault()
    const problem = await send(Object.fromEntries(new FormData(e.target)))
    const wrong = dialog.querySelector(".wrong")
    wrong.hidden = !problem
    if (problem) wrong.innerHTML = problem
    else dialog.close()
  }
  dialog.showModal()
}

const typed = (word, changes) => ({ answer }) =>
  answer.trim().toLowerCase() === word ? show(changes) : `You did not type "${word}". Nothing was changed.`

const actions = {
  start: () => ask("New deal", "You trade with mina.", [
    ["role", "What is your role?", "sender", [["sender", "Sender, I pay"], ["receiver", "Receiver, I deliver and I get paid"]]],
    ["item", "Which item are you dealing?", "Logo for my server"],
    ["price", "How much does the sender pay for all?", "25€"]
  ], (answers) => show({ ...first, step: "roles", ...answers })),
  confirm: () => refused({ ok: "1" }),
  swap: () => refused({ role: other(), ok: "" }, "swap"),
  cancel: () => refused({ step: "cancelled" }),
  address: () => say(youPay() ? "EXAMPLE-nothing-to-pay-here" : "Only the sender can copy this address."),
  amount: () => say(youPay() ? slot.querySelector(".huge").textContent.split(" ")[0] : "Only the sender can copy this amount."),
  release: () => youPay()
    ? ask("Release the money", "The receiver will get the money. This can't be undone. Check your item first.",
      [["answer", 'Type "release" to confirm', "release"]], typed("release", { step: "releasing" }))
    : say("Only the sender can release the money."),
  refund: () => youPay()
    ? say("Only the receiver can send the money back. Open a dispute if there is a problem.")
    : ask("Refund the sender", "The sender will get the money back and you will not be paid. This can't be undone.",
      [["answer", 'Type "refund" to confirm', "refund"]], typed("refund", { step: "refunding" })),
  dispute: () => ask("Open a dispute", "The money stays locked until the staff decides.",
    [["reason", "What is the problem?", youPay() ? "The files are missing" : "They have the files and don't confirm"]], ({ reason }) => show({ step: "disputed", reason })),
  payreceiver: () => refused({ step: "releasing" }),
  paysender: () => refused({ step: "refunding" }),
  wallet: () => (deal.step === "releasing") === youPay() ? say("Only the person who gets the money can type the address.") : ask("Your address", "This is a game: any text works, and it stays on this page.",
    [["address", "Copy it from your wallet, don't type it.", "my wallet"]], () => show({ step: deal.step === "refunding" ? "refunded" : "completed" })),
  vouch: () => ask("Rate the other person", "Everybody sees it before their next deal.",
    [["stars", "How was it?", "5", [5, 4, 3, 2, 1].map((n) => [`${n}`, "★".repeat(n)])]], async () => { say("Thanks, your rating is saved !") }),
  close: () => refused(first)
}

slot.addEventListener("click", (e) => {
  const action = e.target.closest("button")?.dataset.do
  if (!action) return
  secret.hidden = true
  actions[action]?.()
})
slot.addEventListener("change", async ({ target }) => {
  await refused({ coin: target.value, ok: "" }, target.dataset.do)
  // Refused: the menu shows again what was chosen before, so that the same choice can be made another time
  const before = [...target.options].find((o) => o.defaultSelected)
  if (before) before.selected = true
})
secret.querySelector("button").addEventListener("click", () => { secret.hidden = true })
again.addEventListener("click", () => refused(first))
dialog.addEventListener("click", (e) => (e.target === dialog || e.target.closest(".no")) && dialog.close())
dialog.addEventListener("close", () => {
  guide()
  // The button that opened the form is gone with the old card: the keyboard continues from the new one
  if (document.activeElement === document.body) slot.focus({ preventScroll: true })
})
guide()

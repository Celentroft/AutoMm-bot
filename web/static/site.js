// Every page works without this file. It only makes them nicer.
const root = document.documentElement
root.classList.add("js")

addEventListener("scroll", () => root.classList.toggle("scrolled", scrollY > 8), { passive: true })

// The vault follows the step that is in the middle of the screen
const stage = document.querySelector(".stage")
if (stage) {
  const steps = document.querySelectorAll(".steps li")
  const show = (step) => {
    stage.dataset.step = step.dataset.step
    steps.forEach((s) => s.classList.toggle("current", s === step))
  }
  show(steps[0])
  const watcher = new IntersectionObserver(
    (seen) => seen.filter((e) => e.isIntersecting).forEach((e) => show(e.target)),
    { rootMargin: "-55% 0px -44% 0px" }
  )
  steps.forEach((s) => watcher.observe(s))
}

// The same calculation as the bot: the network fee, then 1%. Under 3 times the network fee it refuses the deal
const price = document.querySelector("#price")
if (price) {
  const update = () => {
    document.querySelector(".price output").textContent = `$${price.value}`
    document.querySelectorAll("tr[data-cost]").forEach((row) => {
      const cost = Number(row.dataset.cost), small = price.value < cost * 3
      row.classList.toggle("small", small)
      row.querySelector(".gets").textContent = small ? "too small" : `$${(price.value * 0.99 - cost).toFixed(2)}`
    })
  }
  price.addEventListener("input", update)
  update()
}

const settings = document.querySelector(".settings")
if (settings) {
  let changed = false
  const mark = (value) => {
    changed = value
    settings.classList.toggle("changed", value)
    settings.querySelector(".unsaved").hidden = !value
  }
  settings.addEventListener("change", () => mark(true))
  settings.addEventListener("submit", () => mark(false))
  addEventListener("beforeunload", (e) => changed && e.preventDefault())
  // "Saved." belongs to this visit, not to the address of the page
  if (location.search) history.replaceState(null, "", location.pathname)
}

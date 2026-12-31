const loader = document.getElementById("loader");
window.addEventListener("load", () => {
  if (loader) loader.classList.add("done");
});

const nav = document.getElementById("nav");
window.addEventListener("scroll", () => {
  if (nav) nav.classList.toggle("scrolled", window.scrollY > 24);
}, { passive: true });

const reveals = document.querySelectorAll(".reveal");
if ("IntersectionObserver" in window) {
  const io = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) {
        e.target.classList.add("in");
        io.unobserve(e.target);
      }
    });
  }, { threshold: 0.08 });
  reveals.forEach((el) => io.observe(el));
} else {
  reveals.forEach((el) => el.classList.add("in"));
}

const tabsWrap = document.getElementById("tabs");
const pill = document.getElementById("pill");
const tabs = tabsWrap ? [...tabsWrap.querySelectorAll(".tab")] : [];

function positionPill(tab) {
  if (!tabsWrap || !pill || !tab) return;
  pill.style.width = `${tab.offsetWidth}px`;
  pill.style.transform = `translateX(${tab.offsetLeft - tabsWrap.scrollLeft}px)`;
}

function activateTab(tab, scrollIntoView = false) {
  if (!tab) return;
  tabs.forEach((t) => t.classList.toggle("active", t === tab));
  positionPill(tab);
  if (scrollIntoView) {
    tab.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  }
}

if (tabs.length) {
  const params = new URLSearchParams(window.location.search);
  const initialCat = params.get("cat");
  const activeTab =
    tabs.find((t) => initialCat && t.dataset.cat === initialCat) ||
    tabs.find((t) => t.classList.contains("active")) ||
    tabs[0];
  requestAnimationFrame(() => activateTab(activeTab, false));

  tabsWrap.addEventListener("scroll", () => {
    const current = tabsWrap.querySelector(".tab.active") || tabs[0];
    positionPill(current);
  }, { passive: true });

  window.addEventListener("resize", () => {
    const current = tabsWrap.querySelector(".tab.active") || tabs[0];
    positionPill(current);
  });

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const cat = tab.dataset.cat;
      activateTab(tab, true);
      document.querySelectorAll("#grid .card").forEach((card) => {
        const match = cat === "all" || card.dataset.cat === cat;
        card.classList.toggle("hide", !match);
      });
    });
  });
}
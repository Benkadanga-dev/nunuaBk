(() => {
  const loader = document.getElementById("loader");
  const hideLoader = () => {
    if (loader) loader.classList.add("done");
  };

  window.addEventListener("load", hideLoader, { once: true });
  setTimeout(hideLoader, 1800);

  const nav = document.getElementById("nav");
  const syncNav = () => {
    if (nav) nav.classList.toggle("scrolled", window.scrollY > 24);
  };
  window.addEventListener("scroll", syncNav, { passive: true });
  syncNav();

  const reveals = document.querySelectorAll(".reveal");
  reveals.forEach((el) => el.classList.add("in"));

  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("in");
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.05 }
    );
    reveals.forEach((el) => io.observe(el));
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

  function filterCards(cat) {
    const target = (cat || "all").toLowerCase();
    document.querySelectorAll("#grid .card").forEach((card) => {
      const cardCat = (card.dataset.cat || "").toLowerCase();
      const match = target === "all" || target === "tous" || cardCat === target;
      card.classList.toggle("hide", !match);
    });
  }

  if (tabs.length) {
    const params = new URLSearchParams(window.location.search);
    const initialCat = (params.get("cat") || params.get("category") || "").toLowerCase();
    const activeTab =
      tabs.find((t) => initialCat && (t.dataset.cat || "").toLowerCase() === initialCat) ||
      tabs.find((t) => t.classList.contains("active")) ||
      tabs[0];

    requestAnimationFrame(() => {
      activateTab(activeTab, false);
      if (activeTab && activeTab.dataset.cat) {
        filterCards(activeTab.dataset.cat);
      }
    });

    tabsWrap.addEventListener(
      "scroll",
      () => {
        const current = tabsWrap.querySelector(".tab.active") || tabs[0];
        positionPill(current);
      },
      { passive: true }
    );

    window.addEventListener("resize", () => {
      const current = tabsWrap.querySelector(".tab.active") || tabs[0];
      positionPill(current);
    });

    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const cat = tab.dataset.cat || "all";
        activateTab(tab, true);
        filterCards(cat);
      });
    });
  }
})();
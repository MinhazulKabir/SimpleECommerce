(function () {
    "use strict";

    // Admin mobile sidebar drawer
    const sidebar = document.getElementById("admin-sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    const openBtn = document.getElementById("sidebar-open-btn");
    const closeBtn = document.getElementById("sidebar-close-btn");

    function setSidebar(open) {
        if (!sidebar || !backdrop || open === sidebar.classList.contains("is-open")) return;
        sidebar.classList.toggle("is-open", open);
        backdrop.classList.toggle("is-open", open);
        openBtn.setAttribute("aria-expanded", String(open));
        document.querySelector(".main-wrapper").inert = open;
        document.body.style.overflow = open ? "hidden" : "";
        (open ? closeBtn : openBtn).focus({ preventScroll: true });
    }

    // A desktop sidebar stays visible and should never lock page scrolling.
    matchMedia("(max-width: 960px)").addEventListener("change", () => setSidebar(false));
    if (openBtn) openBtn.addEventListener("click", () => setSidebar(true));
    if (closeBtn) closeBtn.addEventListener("click", () => setSidebar(false));
    if (backdrop) backdrop.addEventListener("click", () => setSidebar(false));

    // Storefront mobile header menu
    const storeMenuBtn = document.getElementById("store-menu-btn");
    const storeMobileMenu = document.getElementById("store-mobile-menu");
    function closeStoreMenu() {
        storeMobileMenu?.classList.remove("is-open");
        storeMenuBtn?.setAttribute("aria-expanded", "false");
    }

    if (storeMenuBtn && storeMobileMenu) {
        storeMenuBtn.addEventListener("click", () => {
            const open = storeMobileMenu.classList.toggle("is-open");
            storeMenuBtn.setAttribute("aria-expanded", String(open));
        });
    }

    matchMedia("(max-width: 1100px)").addEventListener("change", closeStoreMenu);
    const menus = document.querySelectorAll(".nav-dropdown");
    document.addEventListener("click", (event) => {
        if (!storeMenuBtn?.contains(event.target)) closeStoreMenu();
        menus.forEach((menu) => {
            if (!menu.contains(event.target)) menu.open = false;
        });
    });

    document.querySelectorAll(".catalog-sort select, #per-page-select").forEach((control) => {
        control.addEventListener("change", () => control.form.requestSubmit());
    });

    // Keep native touch scrolling and keyboard navigation in sync with the dots.
    const track = document.getElementById("deal-track");
    const controls = document.querySelector(".deal-controls");
    const dotBar = document.querySelector(".deal-dots");
    if (track && controls && dotBar) {
        const dots = dotBar.querySelectorAll("button");
        const current = () => Math.round(track.scrollLeft / track.clientWidth);
        const showDeal = (index) => {
            track.scrollTo({
                left: index * track.clientWidth,
                behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
            });
        };
        controls.hidden = false;
        dotBar.hidden = false;
        controls.querySelectorAll("button").forEach((button) => {
            button.addEventListener("click", () => {
                showDeal((current() + Number(button.dataset.step) + dots.length) % dots.length);
            });
        });
        dots.forEach((dot, i) => dot.addEventListener("click", () => showDeal(i)));
        track.addEventListener("scroll", () => {
            const index = current();
            dots.forEach((dot, i) => dot.setAttribute("aria-current", String(i === index)));
        });
    }

    // Keep keyboard focus inside the active storefront overlay.
    let opener;
    function setOverlayFocus(open, target) {
        document.querySelectorAll(".store-header, .store-container, .store-footer").forEach((region) => {
            region.inert = open;
        });
        if (open) {
            target?.focus();
        } else {
            opener?.focus({ preventScroll: true });
        }
    }

    // Slide-over Cart Drawer
    const cartDrawer = document.getElementById("cart-drawer");
    const cartBackdrop = document.getElementById("cart-backdrop");
    const cartCloseBtn = document.getElementById("cart-close-btn");

    function setCartDrawer(open) {
        if (!cartDrawer || !cartBackdrop || open === cartDrawer.classList.contains("is-open")) return;
        if (open) opener = document.activeElement;
        cartDrawer.classList.toggle("is-open", open);
        cartDrawer.inert = !open;
        cartBackdrop.classList.toggle("is-open", open);
        setOverlayFocus(open, cartCloseBtn);
        document.body.style.overflow = open ? "hidden" : "";
    }

    document.querySelectorAll("[data-open-cart]").forEach((btn) => {
        btn.addEventListener("click", () => setCartDrawer(true));
    });
    if (cartCloseBtn) cartCloseBtn.addEventListener("click", () => setCartDrawer(false));
    if (cartBackdrop) cartBackdrop.addEventListener("click", () => setCartDrawer(false));

    // Auth Modal (Login / Register right from Storefront)
    const authModal = document.getElementById("auth-modal");
    const authCloseBtn = document.getElementById("auth-modal-close");
    const tabButtons = document.querySelectorAll("[data-auth-tab]");
    const tabPanels = document.querySelectorAll("[data-auth-panel]");

    function switchAuthTab(target) {
        tabButtons.forEach((button) => {
            const selected = button.dataset.authTab === target;
            button.classList.toggle("is-active", selected);
            button.setAttribute("aria-pressed", String(selected));
        });
        tabPanels.forEach((p) => p.classList.toggle("hidden", p.dataset.authPanel !== target));
    }

    function openAuthModal(tab) {
        if (!authModal) return;
        opener = document.activeElement;
        switchAuthTab(tab || "login");
        authModal.classList.add("is-open");
        setOverlayFocus(true, authCloseBtn);
        document.body.style.overflow = "hidden";
    }

    function closeAuthModal() {
        if (!authModal?.classList.contains("is-open")) return;
        authModal.classList.remove("is-open");
        setOverlayFocus(false);
        document.body.style.overflow = "";
    }

    document.querySelectorAll("[data-open-auth]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
            if (!authModal) return;
            e.preventDefault();
            openAuthModal(btn.dataset.openAuth);
        });
    });

    tabButtons.forEach((btn) => {
        btn.addEventListener("click", () => switchAuthTab(btn.dataset.authTab));
    });

    if (authCloseBtn) authCloseBtn.addEventListener("click", closeAuthModal);
    if (authModal) {
        authModal.addEventListener("click", (e) => {
            if (e.target === authModal) closeAuthModal();
        });
    }

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            if (storeMobileMenu?.classList.contains("is-open")) storeMenuBtn.focus();
            closeStoreMenu();
            menus.forEach((menu) => {
                if (menu.open) menu.querySelector("summary").focus();
                menu.open = false;
            });
            setSidebar(false);
            setCartDrawer(false);
            closeAuthModal();
        }
    });

    // Password visibility toggle
    document.querySelectorAll("[data-password-toggle]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const wrapper = btn.closest(".password-wrap");
            const input = wrapper ? wrapper.querySelector("input") : null;
            if (!input) return;
            const isHidden = input.type === "password";
            input.type = isHidden ? "text" : "password";
            btn.textContent = isHidden ? "Hide" : "Show";
        });
    });

    // Dismissible flash alerts
    document.querySelectorAll("[data-alert-close]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const alert = btn.closest(".alert");
            if (alert) alert.remove();
        });
    });

    // Print Invoice buttons
    document.querySelectorAll("[data-print-invoice]").forEach((btn) => {
        btn.addEventListener("click", () => window.print());
    });

    // Live Image Upload Preview (Admin Product Form)
    document.querySelectorAll("[data-live-image-wrap]").forEach((wrap) => {
        const fileInput = wrap.querySelector('input[type="file"]');
        const clearCheckbox = wrap.querySelector('input[type="checkbox"][name$="-clear"]');
        const previewImg = wrap.querySelector("[data-preview-img]");
        const emptyHint = wrap.querySelector("[data-preview-empty]");
        let activeObjectUrl = null;

        function updatePreview(src) {
            if (!previewImg) return;
            if (src) {
                previewImg.src = src;
                previewImg.classList.remove("hidden");
                if (emptyHint) emptyHint.classList.add("hidden");
            } else {
                previewImg.src = "";
                previewImg.classList.add("hidden");
                if (emptyHint) emptyHint.classList.remove("hidden");
            }
        }

        if (fileInput) {
            fileInput.addEventListener("change", () => {
                if (activeObjectUrl) {
                    URL.revokeObjectURL(activeObjectUrl);
                    activeObjectUrl = null;
                }
                const file = fileInput.files && fileInput.files[0];
                if (file) {
                    activeObjectUrl = URL.createObjectURL(file);
                    updatePreview(activeObjectUrl);
                    if (clearCheckbox) clearCheckbox.checked = false;
                } else {
                    updatePreview(previewImg ? previewImg.dataset.initialSrc : "");
                }
            });
        }

        if (clearCheckbox) {
            clearCheckbox.addEventListener("change", () => {
                if (clearCheckbox.checked) {
                    if (fileInput) fileInput.value = "";
                    updatePreview("");
                } else {
                    updatePreview(previewImg ? previewImg.dataset.initialSrc : "");
                }
            });
        }
    });

    // Lightweight Quill-Snow-inspired Rich Text Editor for Product details
    document.querySelectorAll('textarea[data-rich-editor="true"]').forEach((textarea) => {
        const shell = document.createElement("div");
        shell.className = "rich-editor-shell";

        const toolbar = document.createElement("div");
        toolbar.className = "rich-toolbar";

        const surface = document.createElement("div");
        surface.className = "rich-surface";
        surface.contentEditable = "true";
        surface.setAttribute("role", "textbox");
        surface.setAttribute("aria-multiline", "true");
        surface.setAttribute(
            "data-placeholder",
            "Write rich product details, key features, specs, warranty & usage tips..."
        );
        surface.innerHTML = textarea.value || "";

        try {
            document.execCommand("defaultParagraphSeparator", false, "p");
        } catch (err) {
            // Ignore browsers that disallow separator configuration.
        }

        const blockSelect = document.createElement("select");
        blockSelect.className = "rich-select";
        blockSelect.setAttribute("aria-label", "Text format");
        [
            { label: "Normal", value: "P" },
            { label: "Heading 2", value: "H2" },
            { label: "Heading 3", value: "H3" },
            { label: "Heading 4", value: "H4" },
            { label: "Quote", value: "BLOCKQUOTE" },
        ].forEach((opt) => {
            const option = document.createElement("option");
            option.value = opt.value;
            option.textContent = opt.label;
            blockSelect.appendChild(option);
        });
        blockSelect.addEventListener("change", () => {
            surface.focus();
            document.execCommand("formatBlock", false, blockSelect.value);
            syncValue();
        });
        toolbar.appendChild(blockSelect);

        const stateButtons = [];
        const groups = [
            [
                { label: "B", title: "Bold", cmd: "bold", style: "font-weight:800;" },
                { label: "I", title: "Italic", cmd: "italic", style: "font-style:italic;" },
                { label: "U", title: "Underline", cmd: "underline", style: "text-decoration:underline;" },
                { label: "S", title: "Strikethrough", cmd: "strikeThrough", style: "text-decoration:line-through;" },
            ],
            [
                { label: "• List", title: "Bulleted List", cmd: "insertUnorderedList" },
                { label: "1. List", title: "Numbered List", cmd: "insertOrderedList" },
                { label: "— Rule", title: "Horizontal Divider", cmd: "insertHorizontalRule" },
            ],
            [
                { label: "Link", title: "Insert Link", cmd: "createLink" },
                { label: "↺", title: "Undo", cmd: "undo" },
                { label: "↻", title: "Redo", cmd: "redo" },
                { label: "Clear", title: "Clear Formatting", cmd: "removeFormat" },
            ],
        ];

        function syncValue() {
            const raw = surface.innerHTML.trim();
            textarea.value = raw === "<br>" || raw === "<p><br></p>" ? "" : raw;
            if (!textarea.value && surface.innerHTML) {
                surface.innerHTML = "";
            }
        }

        function refreshActiveStates() {
            stateButtons.forEach(({ btn, cmd }) => {
                try {
                    btn.classList.toggle("is-active", Boolean(document.queryCommandState(cmd)));
                } catch (err) {
                    // Ignore unsupported queryCommandState checks.
                }
            });
            try {
                const block = (document.queryCommandValue("formatBlock") || "P")
                    .replace(/[<>]/g, "")
                    .toUpperCase();
                if (["P", "H2", "H3", "H4", "BLOCKQUOTE"].includes(block)) {
                    blockSelect.value = block;
                } else {
                    blockSelect.value = "P";
                }
            } catch (err) {
                // Ignore unsupported queryCommandValue checks.
            }
        }

        groups.forEach((group) => {
            const sep = document.createElement("span");
            sep.className = "rich-sep";
            toolbar.appendChild(sep);

            group.forEach((act) => {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "rich-btn";
                btn.textContent = act.label;
                btn.title = act.title;
                if (act.style) btn.setAttribute("style", act.style);
                btn.addEventListener("mousedown", (e) => e.preventDefault());
                btn.addEventListener("click", () => {
                    surface.focus();
                    if (act.cmd === "createLink") {
                        const url = window.prompt("Enter link URL (https://...):");
                        if (url && /^(https?:\/\/|mailto:|\/(?!\/))/i.test(url.trim())) {
                            document.execCommand("createLink", false, url.trim());
                        }
                    } else {
                        document.execCommand(act.cmd, false, null);
                    }
                    syncValue();
                    refreshActiveStates();
                });
                toolbar.appendChild(btn);
                if (["bold", "italic", "underline", "strikeThrough", "insertUnorderedList", "insertOrderedList"].includes(act.cmd)) {
                    stateButtons.push({ btn, cmd: act.cmd });
                }
            });
        });

        surface.addEventListener("paste", (event) => {
            event.preventDefault();
            document.execCommand("insertText", false, event.clipboardData.getData("text/plain"));
        });
        surface.addEventListener("drop", (event) => event.preventDefault());
        surface.addEventListener("input", () => {
            syncValue();
            refreshActiveStates();
        });
        surface.addEventListener("keyup", refreshActiveStates);
        surface.addEventListener("mouseup", refreshActiveStates);

        const form = textarea.closest("form");
        if (form) {
            form.addEventListener("submit", syncValue);
        }

        shell.appendChild(toolbar);
        shell.appendChild(surface);
        textarea.classList.add("hidden");
        textarea.parentNode.insertBefore(shell, textarea);
    });

    // Product Card & Detail Size Selector Chips
    document.querySelectorAll("[data-size-picker]").forEach((picker) => {
        const card = picker.closest("[data-product-scope]");
        const sizeInputs = card ? card.querySelectorAll('input[name="selected_size"]') : [];
        const choices = picker.querySelectorAll("[data-size-choice]");
        choices.forEach((chip) => {
            chip.addEventListener("click", () => {
                choices.forEach((choice) => {
                    choice.classList.toggle("is-selected", choice === chip);
                    choice.setAttribute("aria-pressed", String(choice === chip));
                });
                sizeInputs.forEach((inp) => {
                    inp.value = chip.dataset.sizeChoice;
                });
            });
        });
    });

    // Sync Buy Now quantity with Product Detail / Card quantity input if present
    document.querySelectorAll("[data-buy-now-form]").forEach((form) => {
        form.addEventListener("submit", () => {
            const scope = form.closest("[data-product-scope]");
            const qtyField = scope ? scope.querySelector("[data-add-qty-input]") : null;
            const targetQty = form.querySelector('input[name="quantity"]');
            if (qtyField && targetQty) {
                targetQty.value = qtyField.value || "1";
            }
        });
    });

    // Live Cart & Wishlist Helpers
    function getCsrfToken() {
        const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (input) return input.value;
        const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : "";
    }

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text == null ? "" : String(text);
        return div.innerHTML.replaceAll('"', "&quot;").replaceAll("'", "&#39;");
    }

    const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
    let toastTimeout;
    function showLiveToast(message, isError = false) {
        const container = document.getElementById("live-toast-stack");
        if (!message || !container) return;
        const alert = document.createElement("div");
        alert.className = "alert " + (isError ? "alert-warning" : "alert-success");
        alert.innerHTML = '<span></span><button type="button" class="alert-close" aria-label="Dismiss">&times;</button>';
        alert.querySelector("span").textContent = message;
        alert.querySelector("button").addEventListener("click", () => alert.remove());
        container.replaceChildren(alert);
        clearTimeout(toastTimeout);
        if (!isError) toastTimeout = setTimeout(() => alert.remove(), 3500);
    }

    function renderDrawerItems(items) {
        const body = document.getElementById("cart-drawer-body");
        if (!body) return;
        if (!items || items.length === 0) {
            body.innerHTML =
                '<div class="empty-state" style="padding: 2rem 1rem;">' +
                "<h3>Cart is empty</h3>" +
                "<p>Add any available product from the catalog to start an order.</p>" +
                "</div>";
            return;
        }

        body.innerHTML = items
            .map((item) => {
                const sizeTag = item.selected_size
                    ? '<span class="badge badge-neutral" style="margin-top: 0.25rem;">Size: ' +
                      escapeHtml(item.selected_size) +
                      "</span>"
                    : "";
                return (
                    '<div class="drawer-item" data-drawer-key="' +
                    escapeHtml(item.key) +
                    '">' +
                    '<div class="drawer-item-top">' +
                    '<div style="min-width: 0;">' +
                    '<a href="' +
                    escapeHtml(item.detail_url) +
                    '" class="cell-primary">' +
                    escapeHtml(item.name) +
                    "</a>" +
                    sizeTag +
                    '<span class="cell-sub">' +
                    escapeHtml(item.unit_price) +
                    " &times; " +
                    item.quantity +
                    " = <strong>" +
                    escapeHtml(item.line_total) +
                    "</strong></span>" +
                    "</div>" +
                    '<button type="button" class="btn btn-ghost-danger btn-sm" data-drawer-remove="' +
                    escapeHtml(item.remove_url) +
                    '" data-cart-key="' +
                    escapeHtml(item.key) +
                    '">Remove</button>' +
                    "</div>" +
                    '<div class="drawer-item-bottom">' +
                    '<div class="qty-stepper">' +
                    '<button type="button" class="qty-step-btn" data-drawer-step="-1" data-update-url="' +
                    escapeHtml(item.update_url) +
                    '" data-cart-key="' +
                    escapeHtml(item.key) +
                    '" aria-label="Decrease quantity">&minus;</button>' +
                    '<span class="qty-step-val">' +
                    item.quantity +
                    "</span>" +
                    '<button type="button" class="qty-step-btn" data-drawer-step="1" data-update-url="' +
                    escapeHtml(item.update_url) +
                    '" data-cart-key="' +
                    escapeHtml(item.key) +
                    '" aria-label="Increase quantity">+</button>' +
                    "</div>" +
                    "<strong>" +
                    escapeHtml(item.line_total) +
                    "</strong>" +
                    "</div>" +
                    "</div>"
                );
            })
            .join("");
    }

    function renderProductCardLines(box, productItems) {
        const listEl = box.querySelector("[data-cart-lines-list]");
        if (!listEl) return;
        listEl.innerHTML = productItems
            .map((item) => {
                const sizeChip = item.selected_size
                    ? '<span class="badge badge-neutral">Size ' + escapeHtml(item.selected_size) + "</span>"
                    : '<span class="cell-sub" style="margin: 0;">Qty</span>';
                return (
                    '<div class="live-cart-size-row" data-cart-key="' +
                    escapeHtml(item.key) +
                    '">' +
                    sizeChip +
                    '<div class="inline-cart-stepper">' +
                    '<button type="button" class="qty-step-btn" data-inline-step="-1" data-cart-key="' +
                    escapeHtml(item.key) +
                    '" data-update-url="' +
                    escapeHtml(item.update_url) +
                    '" aria-label="Decrease quantity in cart">&minus;</button>' +
                    '<span class="qty-step-val">' +
                    item.quantity +
                    "</span>" +
                    '<button type="button" class="qty-step-btn" data-inline-step="1" data-cart-key="' +
                    escapeHtml(item.key) +
                    '" data-update-url="' +
                    escapeHtml(item.update_url) +
                    '" aria-label="Increase quantity in cart">+</button>' +
                    "</div>" +
                    "<strong>" +
                    escapeHtml(item.line_total) +
                    "</strong>" +
                    "</div>"
                );
            })
            .join("");
    }

    function applyCartPayload(data) {
        if (!data) return;
        document.querySelectorAll("[data-cart-count]").forEach((el) => {
            el.textContent = String(data.cart_count || 0);
        });
        document.querySelectorAll("[data-cart-subtotal]").forEach((el) => {
            el.textContent = data.cart_subtotal || "$0.00";
        });

        const groupedByProduct = {};
        if (Array.isArray(data.items)) {
            data.items.forEach((it) => {
                if (!groupedByProduct[it.product_id]) {
                    groupedByProduct[it.product_id] = { qty: 0, items: [] };
                }
                groupedByProduct[it.product_id].qty += it.quantity;
                groupedByProduct[it.product_id].items.push(it);
            });
        }

        document.querySelectorAll("[data-product-cart-box]").forEach((box) => {
            const pid = parseInt(box.getAttribute("data-product-cart-box"), 10);
            const group = groupedByProduct[pid];
            const qtyEl = box.querySelector("[data-cart-qty]");
            const totalEl = box.querySelector("[data-cart-total]");

            if (group && group.qty > 0) {
                box.classList.remove("hidden");
                renderProductCardLines(box, group.items);
                if (qtyEl) qtyEl.textContent = String(group.qty);
                if (totalEl && pid === data.product_id) {
                    totalEl.textContent = data.product_cart_total;
                } else if (totalEl) {
                    const sum = group.items.reduce(
                        (acc, it) => acc + parseFloat(String(it.line_total).replace(/[^0-9.-]/g, "") || 0),
                        0
                    );
                    totalEl.textContent = currency.format(sum);
                }
            } else {
                box.classList.add("hidden");
                const listEl = box.querySelector("[data-cart-lines-list]");
                if (listEl) listEl.innerHTML = "";
                if (qtyEl) qtyEl.textContent = "0";
                if (totalEl) totalEl.textContent = "$0.00";
            }
        });

        if (Array.isArray(data.items)) {
            renderDrawerItems(data.items);
        }
    }

    function triggerCartAnimation(sourceEl) {
        if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
        document.querySelectorAll("[data-open-cart]").forEach((cartBtn) => {
            cartBtn.classList.remove("is-cart-bouncing");
            void cartBtn.offsetWidth;
            cartBtn.classList.add("is-cart-bouncing");
        });
        document.querySelectorAll("[data-cart-count]").forEach((badge) => {
            badge.classList.remove("is-count-pop");
            void badge.offsetWidth;
            badge.classList.add("is-count-pop");
        });

        const card = sourceEl ? sourceEl.closest(".product-card") : null;
        if (card) {
            card.classList.remove("is-just-added");
            void card.offsetWidth;
            card.classList.add("is-just-added");
        }

        const headerCart = document.querySelector(".store-header [data-open-cart]");
        if (sourceEl && headerCart) {
            const srcRect = sourceEl.getBoundingClientRect();
            const dstRect = headerCart.getBoundingClientRect();
            if (srcRect.width > 0 && dstRect.width > 0) {
                const dot = document.createElement("span");
                dot.className = "cart-fly-dot";
                dot.textContent = "+1";
                dot.style.left = srcRect.left + srcRect.width / 2 + "px";
                dot.style.top = srcRect.top + srcRect.height / 2 + "px";
                document.body.appendChild(dot);

                requestAnimationFrame(() => {
                    const dx = dstRect.left + dstRect.width / 2 - (srcRect.left + srcRect.width / 2);
                    const dy = dstRect.top + dstRect.height / 2 - (srcRect.top + srcRect.height / 2);
                    dot.style.transform = `translate(${dx}px, ${dy}px) scale(0.55)`;
                    dot.style.opacity = "0";
                });
                setTimeout(() => dot.remove(), 600);
            }
        }
    }

    // Live AJAX Add to Cart forms
    document.querySelectorAll("[data-ajax-cart-form]").forEach((form) => {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const submitBtn = form.querySelector('button[type="submit"]');
            if (submitBtn) submitBtn.disabled = true;
            try {
                const response = await fetch(form.action, {
                    method: "POST",
                    headers: {
                        "X-Requested-With": "XMLHttpRequest",
                        "X-CSRFToken": getCsrfToken(),
                    },
                    body: new FormData(form),
                });
                if (response.redirected) {
                    window.location.href = response.url;
                    return;
                }
                const data = await response.json();
                applyCartPayload(data);
                if (data.ok) {
                    triggerCartAnimation(submitBtn || form);
                }
                showLiveToast(data.message, !data.ok);
            } catch (err) {
                // The POST may have succeeded even if the response was lost.
                showLiveToast("Could not confirm the update. Refresh to check your cart.", true);
            } finally {
                if (submitBtn) submitBtn.disabled = false;
            }
        });
    });

    // Inline +/- Stepper right inside Product Cards & Product Detail
    document.addEventListener("click", async (e) => {
        const stepBtn = e.target.closest("[data-inline-step]");
        if (!stepBtn) return;
        e.preventDefault();

        const scope = stepBtn.closest("[data-product-scope]");
        const sizeInput = scope ? scope.querySelector('input[name="selected_size"]') : null;
        const delta = parseInt(stepBtn.dataset.inlineStep || "0", 10);
        const body = new FormData();
        body.append("csrfmiddlewaretoken", getCsrfToken());
        body.append("delta", String(delta));
        if (stepBtn.dataset.cartKey) {
            body.append("cart_key", stepBtn.dataset.cartKey);
        } else if (sizeInput) {
            body.append("selected_size", sizeInput.value || "");
        }

        try {
            const response = await fetch(stepBtn.dataset.updateUrl, {
                method: "POST",
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: body,
            });
            const data = await response.json();
            applyCartPayload(data);
            if (data.ok && delta > 0) {
                triggerCartAnimation(stepBtn);
            }
        } catch (err) {
            window.location.reload();
        }
    });

    // Interactive DataTables: Live Filter, Instant Client Sort (when single page), and CSV Export
    document.querySelectorAll("[data-datatable]").forEach((section) => {
        const table = section.querySelector("table.responsive-table");
        if (!table) return;
        const tbody = table.querySelector("tbody");
        if (!tbody) return;
        const quickInput = section.querySelector("[data-datatable-search]");
        const csvBtn = section.querySelector("[data-export-csv]");
        const isPaginated = section.dataset.isPaginated === "1";

        if (quickInput) {
            quickInput.addEventListener("input", () => {
                const term = quickInput.value.trim().toLowerCase();
                tbody.querySelectorAll("tr").forEach((tr) => {
                    const text = tr.textContent.toLowerCase();
                    tr.style.display = text.includes(term) ? "" : "none";
                });
            });
        }

        if (!isPaginated) {
            table.querySelectorAll("th[data-sort-col]").forEach((th) => {
                const link = th.querySelector(".sort-th-link");
                if (!link) return;
                link.addEventListener("click", (e) => {
                    e.preventDefault();
                    const colIdx = parseInt(th.dataset.sortCol, 10);
                    const nextDir = th.dataset.sortDir === "asc" ? "desc" : "asc";

                    table.querySelectorAll("th[data-sort-col]").forEach((other) => {
                        delete other.dataset.sortDir;
                        const otherLink = other.querySelector(".sort-th-link");
                        const otherArrow = other.querySelector(".sort-arrow");
                        if (otherLink) otherLink.classList.remove("is-sorted");
                        if (otherArrow) otherArrow.textContent = "⇅";
                    });

                    th.dataset.sortDir = nextDir;
                    const sortControl = document.getElementById("toolbar-sort");
                    if (sortControl) {
                        sortControl.value = nextDir === "asc" ? th.dataset.sortAsc : th.dataset.sortDesc;
                    }
                    link.classList.add("is-sorted");
                    const arrow = link.querySelector(".sort-arrow");
                    if (arrow) arrow.textContent = nextDir === "asc" ? "▲" : "▼";

                    const rows = Array.from(tbody.querySelectorAll("tr"));
                    rows.sort((rowA, rowB) => {
                        const cellA = rowA.children[colIdx];
                        const cellB = rowB.children[colIdx];
                        const rawA = (cellA && (cellA.dataset.sortValue ?? cellA.textContent)) || "";
                        const rawB = (cellB && (cellB.dataset.sortValue ?? cellB.textContent)) || "";
                        const numA = Number(rawA);
                        const numB = Number(rawB);
                        let cmp;
                        if (rawA !== "" && rawB !== "" && !Number.isNaN(numA) && !Number.isNaN(numB)) {
                            cmp = numA - numB;
                        } else {
                            cmp = String(rawA).localeCompare(String(rawB), undefined, {
                                numeric: true,
                                sensitivity: "base",
                            });
                        }
                        return nextDir === "asc" ? cmp : -cmp;
                    });
                    rows.forEach((r) => tbody.appendChild(r));
                });
            });
        }

        if (csvBtn) {
            csvBtn.addEventListener("click", () => {
                const headers = Array.from(table.querySelectorAll("thead th"))
                    .slice(0, -1)
                    .map((th) => th.textContent.replace(/[▲▼⇅]/g, "").trim());
                const visibleRows = Array.from(tbody.querySelectorAll("tr")).filter(
                    (tr) => tr.style.display !== "none"
                );
                const escapeCsv = (val) => {
                    // Spreadsheet apps may execute formulas even inside quoted CSV fields.
                    const text = String(val).replace(/^[=+@-]/, "'$&");
                    return '"' + text.replace(/"/g, '""') + '"';
                };
                const csvLines = [headers.map(escapeCsv).join(",")];
                visibleRows.forEach((tr) => {
                    const cells = Array.from(tr.children)
                        .slice(0, headers.length)
                        .map((td) => td.textContent.replace(/\s+/g, " ").trim());
                    csvLines.push(cells.map(escapeCsv).join(","));
                });
                const blob = new Blob([csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = csvBtn.dataset.exportCsv || "export.csv";
                document.body.appendChild(a);
                a.click();
                a.remove();
                URL.revokeObjectURL(url);
            });
        }
    });

    // Live Cart Drawer +/- & Remove buttons
    const drawerBody = document.getElementById("cart-drawer-body");
    if (drawerBody) {
        drawerBody.addEventListener("click", async (e) => {
            const stepBtn = e.target.closest("[data-drawer-step]");
            const removeBtn = e.target.closest("[data-drawer-remove]");
            if (!stepBtn && !removeBtn) return;

            const btn = stepBtn || removeBtn;
            const url = stepBtn ? stepBtn.dataset.updateUrl : removeBtn.dataset.drawerRemove;
            const body = new FormData();
            body.append("csrfmiddlewaretoken", getCsrfToken());
            body.append("cart_key", btn.dataset.cartKey || "");
            if (stepBtn) {
                body.append("delta", stepBtn.dataset.drawerStep);
            }

            try {
                const response = await fetch(url, {
                    method: "POST",
                    headers: {
                        "X-Requested-With": "XMLHttpRequest",
                        "X-CSRFToken": getCsrfToken(),
                    },
                    body: body,
                });
                const data = await response.json();
                applyCartPayload(data);
            } catch (err) {
                window.location.reload();
            }
        });
    }

    // Live Wishlist Toggle
    document.querySelectorAll("[data-wishlist-form]").forEach((form) => {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const btn = form.querySelector("[data-wishlist-btn]");
            btn.disabled = true;
            try {
                const response = await fetch(form.action, {
                    method: "POST",
                    headers: {
                        "X-Requested-With": "XMLHttpRequest",
                        "X-CSRFToken": getCsrfToken(),
                    },
                    body: new FormData(form),
                });
                if (response.redirected) {
                    window.location.href = response.url;
                    return;
                }
                const data = await response.json();
                if (!data.ok) {
                    showLiveToast(data.message, true);
                    return;
                }
                btn.classList.toggle("is-active", data.wishlisted);
                btn.title = data.wishlisted ? "Remove from wishlist" : "Add to wishlist";
                btn.setAttribute("aria-label", btn.title);
                document.querySelectorAll("[data-wishlist-count]").forEach((el) => {
                    el.textContent = String(data.wishlist_count);
                });
                const grid = form.closest("[data-wishlist-grid]");
                if (grid && !data.wishlisted) {
                    const card = form.closest(".product-card");
                    const adjacent = card.nextElementSibling || card.previousElementSibling;
                    card.remove();
                    grid.hidden = !grid.childElementCount;
                    const empty = document.querySelector("[data-empty-wishlist]");
                    empty.hidden = !grid.hidden;
                    (adjacent?.querySelector("[data-wishlist-btn]") || empty.querySelector("a")).focus({ preventScroll: true });
                }
                showLiveToast(data.message);
            } catch (err) {
                showLiveToast("Could not confirm the update. Refresh to check your wishlist.", true);
            } finally {
                btn.disabled = false;
            }
        });
    });

    // Checkout: Saved Addresses Auto-Fill & Live Delivery Zone Courier Charge
    const checkoutRoot = document.getElementById("checkout-form-panel");
    if (checkoutRoot) {
        const addressesScript = document.getElementById("saved-addresses-data");
        const ratesScript = document.getElementById("courier-rates-data");
        const subtotalScript = document.getElementById("checkout-net-subtotal");
        const savedAddresses = addressesScript ? JSON.parse(addressesScript.textContent) : {};
        const courierRates = ratesScript ? JSON.parse(ratesScript.textContent) : {};
        const netSubtotal = subtotalScript ? parseFloat(JSON.parse(subtotalScript.textContent)) : 0;

        const phoneInput = checkoutRoot.querySelector('input[name="phone"]');
        const cityInput = checkoutRoot.querySelector('input[name="city"]');
        const addressInput = checkoutRoot.querySelector('textarea[name="address"]');
        const savedIdInput = checkoutRoot.querySelector('input[name="saved_address_id"]');
        const courierDisplay = document.getElementById("summary-courier-charge");
        const totalDisplay = document.getElementById("summary-grand-total");
        const placeOrderTotal = document.getElementById("place-order-total");

        function updateCourierTotals() {
            const selectedZone = checkoutRoot.querySelector('input[name="delivery_zone"]:checked');
            const zoneVal = selectedZone ? selectedZone.value : "inside_dhaka";
            const charge = parseFloat(courierRates[zoneVal] || 0);
            const grandTotal = netSubtotal + charge;

            checkoutRoot.querySelectorAll(".zone-radio-card").forEach((card) => {
                const radio = card.querySelector('input[name="delivery_zone"]');
                card.classList.toggle("is-selected", Boolean(radio && radio.checked));
            });

            if (courierDisplay) courierDisplay.textContent = currency.format(charge);
            if (totalDisplay) totalDisplay.textContent = currency.format(grandTotal);
            if (placeOrderTotal) placeOrderTotal.textContent = currency.format(grandTotal);
        }

        checkoutRoot.querySelectorAll('input[name="delivery_zone"]').forEach((radio) => {
            radio.addEventListener("change", updateCourierTotals);
        });

        checkoutRoot.querySelectorAll("[data-saved-address-card]").forEach((card) => {
            card.addEventListener("click", () => {
                const addrId = card.dataset.savedAddressCard;
                checkoutRoot.querySelectorAll("[data-saved-address-card]").forEach((c) =>
                    c.setAttribute("aria-pressed", String(c === card))
                );
                if (addrId === "custom") {
                    if (savedIdInput) savedIdInput.value = "";
                    return;
                }
                const info = savedAddresses[addrId];
                if (!info) return;
                if (savedIdInput) savedIdInput.value = String(info.id);
                if (phoneInput && info.phone) phoneInput.value = info.phone;
                if (cityInput) cityInput.value = info.city;
                if (addressInput) addressInput.value = info.address;
                const zoneRadio = checkoutRoot.querySelector(
                    'input[name="delivery_zone"][value="' + info.delivery_zone + '"]'
                );
                if (zoneRadio) {
                    zoneRadio.checked = true;
                    updateCourierTotals();
                }
            });
        });

        updateCourierTotals();
    }

    // Dynamic Order Item FormSet (Admin Panel)
    const itemsContainer = document.getElementById("order-items-container");
    const addBtn = document.getElementById("add-order-item");
    const emptyTemplate = document.getElementById("empty-item-template");
    const totalFormsInput = document.getElementById("id_items-TOTAL_FORMS");
    const grandTotalEl = document.getElementById("order-grand-total");
    const pricesScript = document.getElementById("product-prices-data");

    if (itemsContainer && totalFormsInput) {
        const productPrices = pricesScript ? JSON.parse(pricesScript.textContent) : {};

        function recalculateOrderPreview() {
            let grandTotal = 0;
            itemsContainer.querySelectorAll(".order-item-row").forEach((row) => {
                if (row.classList.contains("hidden")) return;
                const deleteInput = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
                if (deleteInput && deleteInput.checked) return;

                const qtyInput = row.querySelector('input[name$="-quantity"]');
                const priceInput = row.querySelector('input[name$="-unit_price"]');
                const lineEl = row.querySelector("[data-line-total]");

                const qty = parseFloat(qtyInput ? qtyInput.value : 0) || 0;
                const price = parseFloat(priceInput ? priceInput.value : 0) || 0;
                const lineTotal = qty * price;
                grandTotal += lineTotal;

                if (lineEl) {
                    lineEl.textContent = currency.format(lineTotal);
                }
            });
            if (grandTotalEl) {
                grandTotalEl.textContent = currency.format(grandTotal);
            }
        }

        function bindRowEvents(row) {
            const productSelect = row.querySelector('select[name$="-product"]');
            const qtyInput = row.querySelector('input[name$="-quantity"]');
            const priceInput = row.querySelector('input[name$="-unit_price"]');
            const removeBtn = row.querySelector("[data-remove-item]");
            const deleteCheckbox = row.querySelector('input[type="checkbox"][name$="-DELETE"]');

            if (productSelect && priceInput) {
                productSelect.addEventListener("change", () => {
                    const price = productPrices[productSelect.value];
                    if (price !== undefined) {
                        priceInput.value = price;
                    }
                    recalculateOrderPreview();
                });
            }

            if (qtyInput) qtyInput.addEventListener("input", recalculateOrderPreview);
            if (priceInput) priceInput.addEventListener("input", recalculateOrderPreview);

            if (removeBtn) {
                removeBtn.addEventListener("click", () => {
                    if (deleteCheckbox) {
                        deleteCheckbox.checked = true;
                        row.classList.add("hidden");
                    } else {
                        row.remove();
                    }
                    recalculateOrderPreview();
                });
            }
        }

        itemsContainer.querySelectorAll(".order-item-row").forEach(bindRowEvents);
        recalculateOrderPreview();

        if (addBtn && emptyTemplate) {
            addBtn.addEventListener("click", () => {
                const index = parseInt(totalFormsInput.value, 10);
                const html = emptyTemplate.innerHTML.replaceAll("__prefix__", String(index));
                const wrapper = document.createElement("div");
                wrapper.innerHTML = html.trim();
                const newRow = wrapper.firstElementChild;
                if (newRow) {
                    itemsContainer.appendChild(newRow);
                    totalFormsInput.value = String(index + 1);
                    bindRowEvents(newRow);
                    recalculateOrderPreview();
                }
            });
        }
    }
})();

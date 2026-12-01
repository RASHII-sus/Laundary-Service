/* LaundryPak Interactive 2D/3D UI Controller */
(function () {
    'use strict';

    const prefersReducedMotion =
        window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // 1. Scroll-Reveal Observer (fade-up + side-in transitions)
    function initScrollReveal() {
        const nodes = document.querySelectorAll('.reveal, .slide-in-left, .slide-in-right');
        if (!nodes.length) return;

        if (prefersReducedMotion || !('IntersectionObserver' in window)) {
            nodes.forEach((el) => el.classList.add('is-visible'));
            return;
        }

        const observer = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        entry.target.classList.add('is-visible');
                        observer.unobserve(entry.target);
                    }
                });
            },
            { threshold: 0.12, rootMargin: '0px 0px -30px 0px' }
        );

        nodes.forEach((el) => observer.observe(el));
    }

    // 2. 3D Perspective Tilt Cards
    function init3DTiltCards() {
        if (prefersReducedMotion) return;
        const cards = document.querySelectorAll('[data-tilt-3d]');
        cards.forEach((card) => {
            const maxTilt = parseFloat(card.getAttribute('data-tilt-max') || '8');

            card.addEventListener('mousemove', (e) => {
                const rect = card.getBoundingClientRect();
                const x = (e.clientX - rect.left) / rect.width;
                const y = (e.clientY - rect.top) / rect.height;

                const rotateY = (x - 0.5) * (maxTilt * 2);
                const rotateX = (0.5 - y) * (maxTilt * 2);

                card.style.transform = `rotateX(${rotateX.toFixed(2)}deg) rotateY(${rotateY.toFixed(2)}deg) translateY(-4px)`;
                card.style.setProperty('--shine-x', `${(x * 100).toFixed(1)}%`);
                card.style.setProperty('--shine-y', `${(y * 100).toFixed(1)}%`);
            });

            card.addEventListener('mouseleave', () => {
                card.style.transform = 'rotateX(0deg) rotateY(0deg) translateY(0px)';
            });
        });
    }

    // 3. Auto-dismiss Flash Toasts & Global Toast Helper
    function initToasts() {
        const toasts = document.querySelectorAll('[data-auto-toast]');
        toasts.forEach((toast, idx) => {
            const delay = 5000 + idx * 600;
            setTimeout(() => dismissToast(toast), delay);
        });
    }

    function dismissToast(el) {
        if (!el || !el.parentElement) return;
        el.classList.add('toast-exit');
        setTimeout(() => {
            if (el.parentElement) el.parentElement.removeChild(el);
        }, 260);
    }

    window.lpShowToast = function (message, category) {
        const container = document.getElementById('lp-toast-container');
        if (!container) return;

        const styles = {
            success: 'bg-emerald-50 border-emerald-300 text-emerald-800',
            error: 'bg-rose-50 border-rose-300 text-rose-800',
            warning: 'bg-amber-50 border-amber-300 text-amber-800',
            info: 'bg-sky-50 border-sky-300 text-sky-800',
        };
        const icons = {
            success: 'fa-check-circle text-emerald-500',
            error: 'fa-exclamation-circle text-rose-500',
            warning: 'fa-exclamation-triangle text-amber-500',
            info: 'fa-info-circle text-sky-500',
        };
        const cat = styles[category] ? category : 'info';

        const toast = document.createElement('div');
        toast.className = `toast-enter flex items-center justify-between gap-3 px-4 py-3 rounded-xl border shadow-lg ${styles[cat]}`;
        toast.innerHTML = `
            <div class="flex items-center gap-2.5 text-sm font-medium">
                <i class="fas ${icons[cat]}"></i>
                <span></span>
            </div>
            <button type="button" class="opacity-60 hover:opacity-100 text-xs" aria-label="Dismiss">
                <i class="fas fa-times"></i>
            </button>
        `;
        toast.querySelector('span').textContent = message;
        toast.querySelector('button').addEventListener('click', () => dismissToast(toast));

        container.appendChild(toast);
        setTimeout(() => dismissToast(toast), 4000);
    };

    // 4. Mobile Navbar / Admin Sidebar Toggles
    function initMenus() {
        const navToggle = document.getElementById('mobile-nav-toggle');
        const navMenu = document.getElementById('mobile-nav-menu');
        if (navToggle && navMenu) {
            navToggle.addEventListener('click', () => {
                const isHidden = navMenu.classList.contains('hidden');
                navMenu.classList.toggle('hidden', !isHidden);
                navToggle.setAttribute('aria-expanded', String(isHidden));
            });
        }

        const adminToggle = document.getElementById('admin-sidebar-toggle');
        const adminSidebar = document.getElementById('admin-sidebar');
        const adminBackdrop = document.getElementById('admin-sidebar-backdrop');
        if (adminToggle && adminSidebar) {
            const closeDrawer = () => {
                adminSidebar.classList.add('-translate-x-full');
                if (adminBackdrop) adminBackdrop.classList.add('hidden');
            };
            adminToggle.addEventListener('click', () => {
                adminSidebar.classList.toggle('-translate-x-full');
                if (adminBackdrop) adminBackdrop.classList.toggle('hidden');
            });
            if (adminBackdrop) {
                adminBackdrop.addEventListener('click', closeDrawer);
            }
        }
    }

    // 5. Submit Button Loading State
    function initFormLoadingStates() {
        document.querySelectorAll('form[data-loading-submit]').forEach((form) => {
            form.addEventListener('submit', () => {
                const btn = form.querySelector('button[type="submit"]');
                if (btn && !btn.disabled) {
                    btn.dataset.originalHtml = btn.innerHTML;
                    btn.disabled = true;
                    btn.classList.add('opacity-80', 'cursor-wait');
                    btn.innerHTML = '<i class="fas fa-circle-notch fa-spin mr-2"></i>Processing...';
                }
            });
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        initScrollReveal();
        init3DTiltCards();
        initToasts();
        initMenus();
        initFormLoadingStates();
    });
})();

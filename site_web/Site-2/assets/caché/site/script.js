// ========================================
// SMOOTH SCROLL & NAVIGATION
// ========================================

document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', function (e) {
        e.preventDefault();
        const target = document.querySelector(this.getAttribute('href'));
        if (target) {
            const offsetTop = target.offsetTop - 80; // navbar height
            window.scrollTo({
                top: offsetTop,
                behavior: 'smooth'
            });
        }
    });
});

// ========================================
// NAVBAR SCROLL EFFECT
// ========================================

let lastScroll = 0;
const navbar = document.querySelector('.navbar');

window.addEventListener('scroll', () => {
    const currentScroll = window.pageYOffset;
    
    if (currentScroll > 100) {
        navbar.style.boxShadow = '0 4px 16px rgba(0, 71, 171, 0.15)';
    } else {
        navbar.style.boxShadow = '0 2px 8px rgba(0, 71, 171, 0.08)';
    }
    
    lastScroll = currentScroll;
});

// ========================================
// ACTIVE NAVIGATION LINK
// ========================================

const sections = document.querySelectorAll('section[id]');
const navLinks = document.querySelectorAll('.nav-link');

function updateActiveLink() {
    const scrollPosition = window.pageYOffset + 100;
    
    sections.forEach(section => {
        const sectionTop = section.offsetTop;
        const sectionHeight = section.offsetHeight;
        const sectionId = section.getAttribute('id');
        
        if (scrollPosition >= sectionTop && scrollPosition < sectionTop + sectionHeight) {
            navLinks.forEach(link => {
                link.classList.remove('active');
                if (link.getAttribute('href') === `#${sectionId}`) {
                    link.classList.add('active');
                }
            });
        }
    });
}

window.addEventListener('scroll', updateActiveLink);

// ========================================
// INTERSECTION OBSERVER (ANIMATIONS)
// ========================================

const observerOptions = {
    threshold: 0.1,
    rootMargin: '0px 0px -100px 0px'
};

const observer = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
        if (entry.isIntersecting) {
            entry.target.classList.add('fade-in-up');
            observer.unobserve(entry.target);
        }
    });
}, observerOptions);

// Observe feature cards
document.querySelectorAll('.feature-card').forEach(card => {
    observer.observe(card);
});

// Observe tech categories
document.querySelectorAll('.tech-category').forEach(category => {
    observer.observe(category);
});

// Observe process steps
document.querySelectorAll('.process-step').forEach(step => {
    observer.observe(step);
});

// ========================================
// COUNTER ANIMATION (optional future use)
// ========================================

function animateCounter(element, target, duration = 2000) {
    const start = 0;
    const increment = target / (duration / 16);
    let current = start;
    
    const timer = setInterval(() => {
        current += increment;
        if (current >= target) {
            element.textContent = target;
            clearInterval(timer);
        } else {
            element.textContent = Math.floor(current);
        }
    }, 16);
}

// ========================================
// PERFORMANCE MONITORING
// ========================================

window.addEventListener('load', () => {
    console.log('%c🚀 IMMO360 by NanoApp', 'font-size: 20px; color: #0047AB; font-weight: bold;');
    console.log('%cSite web chargé avec succès', 'font-size: 14px; color: #28A745;');
    
    // Performance metrics
    if (window.performance) {
        const perfData = window.performance.timing;
        const pageLoadTime = perfData.loadEventEnd - perfData.navigationStart;
        console.log(`⏱️ Temps de chargement: ${pageLoadTime}ms`);
    }
});

// ========================================
// RESPONSIVE MENU (mobile - future)
// ========================================

// To be implemented if mobile menu is needed
const createMobileMenu = () => {
    // Mobile menu toggle logic
};

// ========================================
// VIEWER IFRAME OPTIMIZATION
// ========================================

const viewerIframe = document.querySelector('.demo-viewer iframe');
if (viewerIframe) {
    // Add loading state
    viewerIframe.addEventListener('load', () => {
        console.log('✅ Viewer 360° chargé');
    });
    
    // Error handling
    viewerIframe.addEventListener('error', () => {
        console.error('❌ Erreur de chargement du viewer');
    });
}

// ========================================
// EASTER EGG (Konami Code)
// ========================================

let konamiCode = [];
const konamiPattern = ['ArrowUp', 'ArrowUp', 'ArrowDown', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ArrowLeft', 'ArrowRight', 'b', 'a'];

document.addEventListener('keydown', (e) => {
    konamiCode.push(e.key);
    konamiCode = konamiCode.slice(-10);
    
    if (konamiCode.join(',') === konamiPattern.join(',')) {
        console.log('%c🎉 KONAMI CODE ACTIVÉ!', 'font-size: 30px; color: #FFD700; font-weight: bold;');
        console.log('%cVous avez découvert le secret IMMO360! 🚀', 'font-size: 16px; color: #0047AB;');
        // Add special effect here
        document.body.style.animation = 'rainbow 2s linear infinite';
    }
});

// ========================================
// UTILITY FUNCTIONS
// ========================================

// Debounce function for performance
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Throttle function for scroll events
function throttle(func, limit) {
    let inThrottle;
    return function(...args) {
        if (!inThrottle) {
            func.apply(this, args);
            inThrottle = true;
            setTimeout(() => inThrottle = false, limit);
        }
    };
}

// Optimized scroll handler
const optimizedScroll = throttle(() => {
    updateActiveLink();
}, 100);

window.addEventListener('scroll', optimizedScroll);

// Search functionality
document.querySelector('.search-box').addEventListener('input', function() {
    const query = this.value;
    const productList = document.getElementById('product-listings');

    if (query) {
        fetch(`/search?query=${query}`)
            .then(response => response.json())
            .then(data => {
                productList.innerHTML = ''; // Clear previous results
                if (data.products.length > 0) {
                    data.products.forEach(product => {
                        productList.innerHTML += `
                            <div class="product">
                                <img src="${product.product_picture}" alt="${product.product_name}">
                                <h3>${product.product_name}</h3>
                                <p class="current-price">$${product.current_price}</p>
                                ${product.previous_price ? `<p class="previous-price">Was: ${product.previous_price} AED</p>` : ''}
                                <p class="stock-status">${product.in_stock ? 'In Stock' : 'Out of Stock'}</p>
                                ${product.flash_sale ? '<p class="flash-sale">Flash Sale!</p>' : ''}
                                <p class="date-added">Added on: ${product.date_added}</p>
                            </div>`;
                    });
                } else {
                    productList.innerHTML = '<p>No products found for your search.</p>';
                }
            })
            .catch(error => console.error('Error fetching search results:', error));
    } else {
        // Clear search results if search box is empty
        productList.innerHTML = ''; // Clear product listings
    }
});
function startCountdown(targetDate) {
    const countdownElement = document.getElementById('countdown');

    function updateCountdown() {
        const now = new Date().getTime();
        const distance = targetDate - now;

        if (distance < 0) {
            countdownElement.textContent = 'Time is up!';
            clearInterval(interval);
            return;
        }

        const days = Math.floor(distance / (1000 * 60 * 60 * 24));
        const hours = Math.floor((distance % (1000 * 60 * 60 * 24)) / (1000 * 60 * 60));
        const minutes = Math.floor((distance % (1000 * 60 * 60)) / (1000 * 60));
        const seconds = Math.floor((distance % (1000 * 60)) / 1000);

        countdownElement.textContent = `${days}d ${hours}h ${minutes}m ${seconds}s`;
    }

    const interval = setInterval(updateCountdown, 1000);
    updateCountdown();
}

window.onload = () => {
    const targetDate = new Date('December 10, 2024 15:00:00').getTime();
    startCountdown(targetDate);
};
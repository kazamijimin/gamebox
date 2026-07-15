// Area Chart Example
var ctxArea = document.getElementById('myAreaChart').getContext('2d');
var myAreaChart = new Chart(ctxArea, {
    type: 'line',
    data: {
        labels: JSON.parse('{{ labels | tojson | safe }}'),
        datasets: [{
            label: 'Total Sales',
            data: JSON.parse('{{ data | tojson | safe }}'),
            backgroundColor: 'rgba(75, 192, 192, 0.2)',
            borderColor: 'rgba(75, 192, 192, 1)',
            borderWidth: 1
        }]
    },
    options: {
        scales: {
            x: {
                title: {
                    display: true,
                    text: 'Month'
                }
            },
            y: {
                beginAtZero: true,
                title: {
                    display: true,
                    text: 'Total Sales'
                }
            }
        }
    }
});

// Bar Chart Example
var ctxBar = document.getElementById('myBarChart').getContext('2d');
var myBarChart = new Chart(ctxBar, {
    type: 'bar',
    data: {
        labels: JSON.parse('{{ labels | tojson | safe }}'),
        datasets: [{
            label: 'Total Sales',
            data: JSON.parse('{{ data | tojson | safe }}'),
            backgroundColor: 'rgba(54, 162, 235, 0.2)',
            borderColor: 'rgba(54, 162, 235, 1)',
            borderWidth: 1
        }]
    },
    options: {
        scales: {
            x: {
                title: {
                    display: true,
                    text: 'Month'
                }
            },
            y: {
                beginAtZero: true,
                title: {
                    display: true,
                    text: 'Total Sales'
                }
            }
        }
    }
});

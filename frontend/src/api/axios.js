import axios from 'axios'

// Create axios instance with base URL
const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
})

// Request interceptor to add JWT token
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// Response interceptor to handle 401 errors and suspended-account 403 responses
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const statusCode = error.response?.status
    const detail = error.response?.data?.detail
    const isSuspended =
      statusCode === 403 &&
      typeof detail === 'string' &&
      detail.toLowerCase().includes('suspended')

    if (statusCode === 401 || isSuspended) {
      localStorage.removeItem('token')
      localStorage.removeItem('user')
      window.dispatchEvent(new Event('auth:unauthorized'))
    }
    return Promise.reject(error)
  }
)

export default api

import { createContext, useState, useContext, useEffect } from 'react'
import { authAPI } from '../api'
import api from '../api/axios'

const AuthContext = createContext(null)

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  const fetchUserInfo = async () => {
    try {
      const response = await api.get('/auth/me')
      return response.data
    } catch {
      return null
    }
  }

  useEffect(() => {
    const handleUnauthorized = () => {
      setUser(null)
      setLoading(false)
    }
    window.addEventListener('auth:unauthorized', handleUnauthorized)
    return () => window.removeEventListener('auth:unauthorized', handleUnauthorized)
  }, [])

  useEffect(() => {
    const token = localStorage.getItem('token')

    if (token) {
      const cachedUser = localStorage.getItem('user')

      if (cachedUser) {
        try {
          const parsedUser = JSON.parse(cachedUser)
          if (parsedUser.id) {
            setUser(parsedUser)
            setLoading(false)
          }
        } catch {
          // Invalid cached user — fall through to fetch
        }
      }

      fetchUserInfo().then(userInfo => {
        if (userInfo) {
          setUser(userInfo)
          localStorage.setItem('user', JSON.stringify(userInfo))
        } else {
          setUser(null)
          localStorage.removeItem('token')
          localStorage.removeItem('user')
        }
        setLoading(false)
      })
    } else {
      setLoading(false)
    }
  }, [])

  const login = async (email, password) => {
    const response = await authAPI.login(email, password)
    const { access_token } = response.data
    localStorage.setItem('token', access_token)

    const userInfo = await fetchUserInfo()
    if (userInfo) {
      setUser(userInfo)
      localStorage.setItem('user', JSON.stringify(userInfo))
    }

    return response
  }

  const signup = async (email, password, full_name) => {
    const response = await authAPI.register(email, password, full_name)
    return response
  }

  const acceptInvite = async (token, password, passwordConfirm) => {
    const response = await authAPI.acceptInvite(token, password, passwordConfirm)
    const { access_token } = response.data || {}
    if (access_token) {
      localStorage.setItem('token', access_token)
      const userInfo = await fetchUserInfo()
      if (userInfo) {
        setUser(userInfo)
        localStorage.setItem('user', JSON.stringify(userInfo))
      }
    }
    return response
  }

  const verifyEmail = async (payload) => {
    const response = await authAPI.verifyEmail(payload)
    const { access_token } = response.data || {}
    if (access_token) {
      localStorage.setItem('token', access_token)
      const userInfo = await fetchUserInfo()
      if (userInfo) {
        setUser(userInfo)
        localStorage.setItem('user', JSON.stringify(userInfo))
      }
    }
    return response
  }

  const logout = () => {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    setUser(null)
  }

  const value = {
    user,
    login,
    signup,
    acceptInvite,
    verifyEmail,
    logout,
    loading,
    fetchUserInfo,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuth = () => {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}

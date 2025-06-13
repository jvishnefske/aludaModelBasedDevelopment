#pragma once

#include <string>
#include <vector>
#include <cstdint> // For uint8_t, int32_t etc.
#include <stdexcept> // For std::runtime_error
#include <cstring>   // For memcpy
#include <type_traits> // For std::is_enum_v, std::underlying_type_t

namespace Aluda { namespace Serialization {

// Note on Endianness:
// For MVP, this implementation assumes the host system's endianness for primitive types.
// A production-grade serializer would include explicit byte order conversion (e.g., using
// ntohl/htonl or custom byte swapping functions) to ensure portability across different
// architectures. This is a known limitation for the current MVP.

class Serializer {
public:
    std::vector<uint8_t> buffer;

    // Constructor to reserve initial capacity
    explicit Serializer(size_t initial_capacity = 256) {
        buffer.reserve(initial_capacity);
    }

    // Helper to write raw bytes
    void write_bytes(const void* data, size_t size) {
        const uint8_t* bytes = static_cast<const uint8_t*>(data);
        buffer.insert(buffer.end(), bytes, bytes + size);
    }

    template<typename T>
    Serializer& operator<<(const T& value) {
        if constexpr (std::is_same_v<T, float>) {
            write_bytes(&value, sizeof(float));
        } else if constexpr (std::is_same_v<T, int32_t>) {
            write_bytes(&value, sizeof(int32_t));
        } else if constexpr (std::is_same_v<T, bool>) {
            uint8_t b_val = value ? 1 : 0;
            write_bytes(&b_val, sizeof(uint8_t));
        } else if constexpr (std::is_same_v<T, std::string>) {
            // Write string length first (as int32_t)
            int32_t len = static_cast<int32_t>(value.length());
            *this << len;
            // Then write string data
            write_bytes(value.data(), len);
        } else if constexpr (std::is_enum_v<T>) {
            // Serialize enums as their underlying integer type
            *this << static_cast<std::underlying_type_t<T>>(value);
        } else {
            // Fallback for custom types: requires them to have their own operator<<
            // This allows chaining for complex types (e.g., structs)
            value.serialize(*this); // Assumes custom types have a serialize method
        }
        return *this;
    }

    // Overload for std::vector<T>
    template<typename T>
    Serializer& operator<<(const std::vector<T>& vec) {
        // Write vector size first (as int32_t)
        int32_t size = static_cast<int32_t>(vec.size());
        *this << size;
        // Then write each element
        for (const auto& item : vec) {
            *this << item;
        }
        return *this;
    }

    // Get the serialized buffer
    const std::vector<uint8_t>& get_buffer() const {
        return buffer;
    }

    // Get the size of the serialized data
    size_t size() const {
        return buffer.size();
    }

    // Clear the buffer for reuse
    void reset() {
        buffer.clear();
    }
};

class Deserializer {
public:
    const std::vector<uint8_t>& buffer;
    size_t current_pos = 0;

    Deserializer(const std::vector<uint8_t>& buf) : buffer(buf) {}

    // Helper to read raw bytes
    void read_bytes(void* data, size_t size) {
        if (current_pos + size > buffer.size()) {
            throw std::runtime_error("Deserialization error: Not enough data in buffer.");
        }
        std::memcpy(data, buffer.data() + current_pos, size);
        current_pos += size;
    }

    template<typename T>
    Deserializer& operator>>(T& value) {
        if constexpr (std::is_same_v<T, float>) {
            read_bytes(&value, sizeof(float));
        } else if constexpr (std::is_same_v<T, int32_t>) {
            read_bytes(&value, sizeof(int32_t));
        } else if constexpr (std::is_same_v<T, bool>) {
            uint8_t b_val;
            read_bytes(&b_val, sizeof(uint8_t));
            value = (b_val != 0);
        } else if constexpr (std::is_same_v<T, std::string>) {
            // Read string length first
            int32_t len;
            *this >> len;
            if (len < 0 || current_pos + len > buffer.size()) {
                throw std::runtime_error("Deserialization error: Invalid string length or not enough data.");
            }
            value.assign(reinterpret_cast<const char*>(buffer.data() + current_pos), len);
            current_pos += len;
        } else if constexpr (std::is_enum_v<T>) {
            // Deserialize enums from their underlying integer type
            std::underlying_type_t<T> temp_val;
            *this >> temp_val;
            value = static_cast<T>(temp_val);
        } else {
            // Fallback for custom types: requires them to have their own operator>>
            // This allows chaining for complex types (e.g., structs)
            value.deserialize(*this); // Assumes custom types have a deserialize method
        }
        return *this;
    }

    // Overload for std::vector<T>
    template<typename T>
    Deserializer& operator>>(std::vector<T>& vec) {
        // Read vector size first
        int32_t size;
        *this >> size;
        if (size < 0) {
            throw std::runtime_error("Deserialization error: Invalid vector size.");
        }
        vec.clear();
        vec.reserve(size); // Pre-allocate for efficiency
        // Read each element
        for (int32_t i = 0; i < size; ++i) {
            T item;
            *this >> item;
            vec.push_back(item);
        }
        return *this;
    }

    // Get the number of bytes read so far
    size_t bytes_read() const {
        return current_pos;
    }

    // Check if all data has been read
    bool is_complete() const {
        return current_pos == buffer.size();
    }
};

}} // namespace Aluda::Serialization

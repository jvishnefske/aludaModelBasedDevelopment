#pragma once

#include <string>
#include <vector>
#include <cstdint> // For uint8_t, int32_t etc.
#include <stdexcept> // For std::runtime_error
#include <cstring>   // For memcpy
#include <type_traits> // For std::is_enum_v, std::underlying_type_t
#include <functional> // For std::function in read/write_vector
#include <cstdlib>   // For std::abort
#include <iostream>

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
    explicit Serializer(size_t initial_capacity = 256U) {
        buffer.reserve(initial_capacity);
    }

    // Helper to write raw bytes
    void write_bytes(const void* data, size_t size) {
        const auto* bytes = static_cast<const uint8_t*>(data);
        buffer.insert(buffer.end(), bytes, bytes + size);
    }

    // Specific write methods for primitive types
    void write_float(float value) {
        write_bytes(&value, sizeof(float));
    }

    void write_int32(int32_t value) {
        write_bytes(&value, sizeof(int32_t));
    }

    void write_bool(bool value) {
        uint8_t b_val = value ? 1 : 0;
        write_bytes(&b_val, sizeof(uint8_t));
    }

    void write_string(const std::string& value) {
        // Write string length first (as int32_t)
        auto len = static_cast<int32_t>(value.length());
        write_int32(len);
        // Then write string data
        write_bytes(value.data(), len);
    }

    // Generic write for custom types (requires them to have a serialize function)
    template<typename T>
    void write_custom(const T& value) {
        serialize(*this, value); // Assumes a global or namespaced serialize function
    }

    // Write for std::vector<T>
    template<typename T, typename SerializeFn>
    void write_vector(const std::vector<T>& vec, SerializeFn serialize_element) {
        // Write vector size first (as int32_t)
        auto size = static_cast<int32_t>(vec.size());
        write_int32(size);
        // Then write each element using the provided serialize_element function
        for (const auto& item : vec) {
            serialize_element(*this, item);
        }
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
    std::vector<uint8_t> buffer;  // Copy instead of reference to avoid const reference member
    size_t current_pos = 0;

    explicit Deserializer(const std::vector<uint8_t>& buf) : buffer(buf) {}

    // Helper to read raw bytes
    void read_bytes(void* data, size_t size) {
        if (current_pos + size > buffer.size()) {
            // In a no-exception environment, this would typically be an assert,
            // a return code, or a fatal error handler.
            // For MVP, we'll use std::abort() to stop execution on critical error.
            std::cerr << "Deserialization error: Not enough data in buffer. Aborting." << std::endl;
            std::abort();
        }
        std::memcpy(data, buffer.data() + current_pos, size);
        current_pos += size;
    }

    // Specific read methods for primitive types
    float read_float() {
        float value = 0.0F;  // Initialize to avoid warning
        read_bytes(&value, sizeof(float));
        return value;
    }

    int32_t read_int32() {
        int32_t value = 0;  // Initialize to avoid warning
        read_bytes(&value, sizeof(int32_t));
        return value;
    }

    bool read_bool() {
        uint8_t b_val = 0;  // Initialize to avoid warning
        read_bytes(&b_val, sizeof(uint8_t));
        return (b_val != 0);
    }

    std::string read_string() {
        // Read string length first
        int32_t len = read_int32();
        if (len < 0 || current_pos + len > buffer.size()) {
            std::cerr << "Deserialization error: Invalid string length or not enough data. Aborting." << std::endl;
            std::abort();
        }
        std::string value;
        value.assign(reinterpret_cast<const char*>(buffer.data() + current_pos), len);
        current_pos += len;
        return value;
    }

    // Generic read for custom types (requires them to have a deserialize function)
    template<typename T>
    void read_custom(T& value) {
        deserialize(*this, value); // Assumes a global or namespaced deserialize function
    }

    // Read for std::vector<T>
    template<typename T, typename DeserializeFn>
    void read_vector(std::vector<T>& vec, DeserializeFn deserialize_element) {
        // Read vector size first
        int32_t size = read_int32();
        if (size < 0) {
            std::cerr << "Deserialization error: Invalid vector size. Aborting." << std::endl;
            std::abort();
        }
        vec.clear();
        vec.reserve(size); // Pre-allocate for efficiency
        // Read each element
        for (int32_t i = 0; i < size; ++i) {
            T item;
            deserialize_element(*this, item);
            vec.push_back(item);
        }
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

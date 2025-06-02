#ifndef ALUDA_SERIALIZATION_HPP
#define ALUDA_SERIALIZATION_HPP

#include <string>
#include <vector>
#include <map>
#include <cstdint>
#include <cstring> // For strcmp
#include <stdexcept> // For std::runtime_error
#include <type_traits> // For std::is_enum_v

namespace Aluda { namespace Serialization {

// Simple dummy Serializer/Deserializer for concept.
// Real implementation would handle byte order, variable-length encoding etc.
class Serializer {
public:
    std::string buffer; // Store as string for simplicity

    template<typename T>
    Serializer& operator<<(const T& value) {
        if constexpr (std::is_same_v<T, float>) {
            buffer += std::to_string(value);
        } else if constexpr (std::is_same_v<T, int32_t>) {
            buffer += std::to_string(value);
        } else if constexpr (std::is_same_v<T, bool>) {
            buffer += (value ? "true" : "false");
        } else if constexpr (std::is_same_v<T, std::string>) {
            // Simplified size prefix and then value - actual implementation needs real byte-length
            buffer += std::to_string(value.size());
            buffer += ":"; // Separator for string length
            buffer += value;
        } else if constexpr (std::is_enum_v<T>) { // For enums, serialize underlying integer
            buffer += std::to_string(static_cast<int32_t>(value));
        } else {
            // For custom structs, assume a serialize method (POD)
            value.serialize(*this);
        }
        buffer += ";"; // Simple delimiter for demonstration
        return *this;
    }
};

class Deserializer {
public:
    std::string buffer;
    size_t current_pos = 0;

    Deserializer(const std::string& buf) : buffer(buf) {}

    template<typename T>
    Deserializer& operator>>(T& value) {
        size_t semicolon_pos = buffer.find(';', current_pos);
        if (semicolon_pos == std::string::npos) {
            throw std::runtime_error("Serialization error: missing delimiter");
        }
        std::string segment = buffer.substr(current_pos, semicolon_pos - current_pos);
        
        if constexpr (std::is_same_v<T, float>) {
            value = std::stof(segment);
        } else if constexpr (std::is_same_v<T, int32_t>) {
            value = std::stoi(segment);
        } else if constexpr (std::is_same_v<T, bool>) {
            value = (segment == "true");
        } else if constexpr (std::is_same_v<T, std::string>) {
            // Highly simplified: assuming size prefix then colon, then string
            size_t colon_pos = segment.find(':');
            if (colon_pos != std::string::npos) {
                // int len = std::stoi(segment.substr(0, colon_pos)); // Use the length
                value = segment.substr(colon_pos + 1);
            } else {
                value = segment; // No length prefix for simplicity
            }
        } else if constexpr (std::is_enum_v<T>) { // For enums, deserialize underlying integer
            value = static_cast<T>(std::stoi(segment));
        } else {
            // For custom structs, assume a deserialize method
            value.deserialize(*this);
        }
        current_pos = semicolon_pos + 1;
        return *this;
    }
};

}} // namespace Aluda::Serialization

#endif // ALUDA_SERIALIZATION_HPP

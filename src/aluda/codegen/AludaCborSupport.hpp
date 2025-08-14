#pragma once

#include <cstdint>   // For uint8_t
#include <functional> // For std::function
#include <iostream>  // For std::cout (placeholder actions)
#include <string>    // For std::string (for placeholder messages)
#include <iomanip>   // For std::hex, std::dec
#include <vector>    // For std::vector
#include <cstring>   // For memcpy
#include <stdexcept> // For exceptions
#include <array>     // For std::array

namespace Aluda { namespace CborSupport {

// CBOR constants
constexpr uint8_t CBOR_ADDITIONAL_INFO_MASK = 0x1FU;
constexpr uint8_t CBOR_MAJOR_TYPE_SHIFT = 5U;
constexpr uint64_t CBOR_SMALL_VALUE_LIMIT = 24U;
constexpr uint32_t CBOR_BYTE1_LIMIT = 0xFFU;
constexpr uint32_t CBOR_BYTE2_LIMIT = 0xFFFFU;
constexpr uint64_t CBOR_BYTE4_LIMIT = 0xFFFFFFFFU;
constexpr uint8_t CBOR_FALSE_VALUE = 20U;
constexpr uint8_t CBOR_TRUE_VALUE = 21U;
constexpr uint8_t CBOR_NULL_VALUE = 22U;
constexpr size_t CBOR_DEFAULT_BUFFER_CAPACITY = 1024U;

// CBOR Major Types
enum class MajorType : uint8_t {
    UnsignedInteger = 0,
    NegativeInteger = 1,
    ByteString = 2,
    TextString = 3,
    Array = 4,
    Map = 5,
    Tag = 6,
    SimpleOrFloat = 7
};

// CBOR Additional Information values
enum class AdditionalInfo : uint8_t {
    Direct = 0,    // 0-23: Direct value
    Byte1 = 24,    // 1-byte follows
    Byte2 = 25,    // 2-byte follows
    Byte4 = 26,    // 4-byte follows  
    Byte8 = 27,    // 8-byte follows
    Reserved28 = 28,
    Reserved29 = 29,
    Reserved30 = 30,
    Indefinite = 31
};

// Exception classes for CBOR operations
class CborException : public std::runtime_error {
public:
    explicit CborException(const std::string& msg) : std::runtime_error("CBOR Error: " + msg) {}
};

class CborEncodeException : public CborException {
public:
    explicit CborEncodeException(const std::string& msg) : CborException("Encode: " + msg) {}
};

class CborDecodeException : public CborException {
public:
    explicit CborDecodeException(const std::string& msg) : CborException("Decode: " + msg) {}
};

// Forward declarations
class CborEncoder;
class CborDecoder;

// CBOR Encoder class
class CborEncoder {
private:
    std::vector<uint8_t> buffer_;
    
    void encode_header(MajorType major, uint64_t value) {
        uint8_t first_byte = static_cast<uint8_t>(static_cast<uint8_t>(major) << CBOR_MAJOR_TYPE_SHIFT);
        
        if (value < CBOR_SMALL_VALUE_LIMIT) {
            first_byte |= static_cast<uint8_t>(value);
            buffer_.push_back(first_byte);
        } else if (value <= CBOR_BYTE1_LIMIT) {
            first_byte |= static_cast<uint8_t>(AdditionalInfo::Byte1);
            buffer_.push_back(first_byte);
            buffer_.push_back(static_cast<uint8_t>(value));
        } else if (value <= CBOR_BYTE2_LIMIT) {
            first_byte |= static_cast<uint8_t>(AdditionalInfo::Byte2);
            buffer_.push_back(first_byte);
            buffer_.push_back(static_cast<uint8_t>(value >> 8U));
            buffer_.push_back(static_cast<uint8_t>(value & CBOR_BYTE1_LIMIT));
        } else if (value <= CBOR_BYTE4_LIMIT) {
            first_byte |= static_cast<uint8_t>(AdditionalInfo::Byte4);
            buffer_.push_back(first_byte);
            buffer_.push_back(static_cast<uint8_t>(value >> 24U));
            buffer_.push_back(static_cast<uint8_t>(value >> 16U));
            buffer_.push_back(static_cast<uint8_t>(value >> 8U));
            buffer_.push_back(static_cast<uint8_t>(value & CBOR_BYTE1_LIMIT));
        } else {
            first_byte |= static_cast<uint8_t>(AdditionalInfo::Byte8);
            buffer_.push_back(first_byte);
            for (int i = 7; i >= 0; --i) {
                buffer_.push_back(static_cast<uint8_t>((value >> (static_cast<uint64_t>(i) * 8U)) & CBOR_BYTE1_LIMIT));
            }
        }
    }

public:
    CborEncoder() { buffer_.reserve(CBOR_DEFAULT_BUFFER_CAPACITY); }
    
    // Reset encoder for reuse
    void reset() { buffer_.clear(); }
    
    // Get encoded data
    const std::vector<uint8_t>& data() const { return buffer_; }
    size_t size() const { return buffer_.size(); }

    // Encode unsigned integer
    void encode_uint(uint64_t value) {
        encode_header(MajorType::UnsignedInteger, value);
    }
    
    // Encode signed integer
    void encode_int(int64_t value) {
        if (value >= 0) {
            encode_uint(static_cast<uint64_t>(value));
        } else {
            encode_header(MajorType::NegativeInteger, static_cast<uint64_t>(-1 - value));
        }
    }
    
    // Encode boolean
    void encode_bool(bool value) {
        uint8_t byte = static_cast<uint8_t>(static_cast<uint8_t>(MajorType::SimpleOrFloat) << CBOR_MAJOR_TYPE_SHIFT);
        byte |= value ? CBOR_TRUE_VALUE : CBOR_FALSE_VALUE;
        buffer_.push_back(byte);
    }
    
    // Encode null
    void encode_null() {
        uint8_t byte = static_cast<uint8_t>(static_cast<uint8_t>(MajorType::SimpleOrFloat) << CBOR_MAJOR_TYPE_SHIFT) | CBOR_NULL_VALUE;
        buffer_.push_back(byte);
    }
    
    // Encode float
    void encode_float(float value) {
        uint8_t byte = static_cast<uint8_t>(static_cast<uint8_t>(MajorType::SimpleOrFloat) << CBOR_MAJOR_TYPE_SHIFT) | static_cast<uint8_t>(AdditionalInfo::Byte4);
        buffer_.push_back(byte);
        
        uint32_t float_bits;
        std::memcpy(&float_bits, &value, sizeof(float_bits));
        
        // Convert to big-endian
        buffer_.push_back(static_cast<uint8_t>((float_bits >> 24U) & CBOR_BYTE1_LIMIT));
        buffer_.push_back(static_cast<uint8_t>((float_bits >> 16U) & CBOR_BYTE1_LIMIT));
        buffer_.push_back(static_cast<uint8_t>((float_bits >> 8U) & CBOR_BYTE1_LIMIT));
        buffer_.push_back(static_cast<uint8_t>(float_bits & CBOR_BYTE1_LIMIT));
    }
    
    // Encode double
    void encode_double(double value) {
        uint8_t byte = static_cast<uint8_t>(static_cast<uint8_t>(MajorType::SimpleOrFloat) << CBOR_MAJOR_TYPE_SHIFT) | static_cast<uint8_t>(AdditionalInfo::Byte8);
        buffer_.push_back(byte);
        
        uint64_t double_bits;
        std::memcpy(&double_bits, &value, sizeof(double_bits));
        
        // Convert to big-endian
        for (int i = 7; i >= 0; --i) {
            buffer_.push_back(static_cast<uint8_t>((double_bits >> (static_cast<uint64_t>(i) * 8U)) & CBOR_BYTE1_LIMIT));
        }
    }
    
    // Encode string
    void encode_string(const std::string& str) {
        encode_header(MajorType::TextString, str.length());
        buffer_.insert(buffer_.end(), str.begin(), str.end());
    }
    
    // Encode byte string
    void encode_bytes(const std::vector<uint8_t>& bytes) {
        encode_header(MajorType::ByteString, bytes.size());
        buffer_.insert(buffer_.end(), bytes.begin(), bytes.end());
    }
    
    // Encode array header (caller must encode array elements)
    void encode_array_header(size_t count) {
        encode_header(MajorType::Array, count);
    }
    
    // Encode map header (caller must encode key-value pairs)
    void encode_map_header(size_t count) {
        encode_header(MajorType::Map, count);
    }
    
    // Convenience method to encode vector
    template<typename T>
    void encode_vector(const std::vector<T>& vec);
    
    // Template specializations for common types
    void encode_vector(const std::vector<int32_t>& vec) {
        encode_array_header(vec.size());
        for (const auto& item : vec) {
            encode_int(item);
        }
    }
    
    void encode_vector(const std::vector<float>& vec) {
        encode_array_header(vec.size());
        for (const auto& item : vec) {
            encode_float(item);
        }
    }
    
    void encode_vector(const std::vector<std::string>& vec) {
        encode_array_header(vec.size());
        for (const auto& item : vec) {
            encode_string(item);
        }
    }
};

// CBOR Decoder class
class CborDecoder {
private:
    const uint8_t* data_;
    size_t size_;
    size_t pos_;
    
    uint8_t read_byte() {
        if (pos_ >= size_) {
            throw CborDecodeException("Unexpected end of data");
        }
        return data_[pos_++];
    }
    
    uint64_t read_additional_info(uint8_t ai) {
        switch (ai) {
            case static_cast<uint8_t>(AdditionalInfo::Byte1): return read_byte();
            case static_cast<uint8_t>(AdditionalInfo::Byte2): {
                uint16_t value = static_cast<uint16_t>(static_cast<uint16_t>(read_byte()) << 8U) | read_byte();
                return value;
            }
            case static_cast<uint8_t>(AdditionalInfo::Byte4): {
                uint32_t value = 0;
                for (int i = 0; i < 4; ++i) {
                    value = (value << 8U) | read_byte();
                }
                return value;
            }
            case static_cast<uint8_t>(AdditionalInfo::Byte8): {
                uint64_t value = 0;
                for (int i = 0; i < 8; ++i) {
                    value = (value << 8U) | read_byte();
                }
                return value;
            }
            default:
                if (ai < CBOR_SMALL_VALUE_LIMIT) return ai;
                throw CborDecodeException("Invalid additional info: " + std::to_string(ai));
        }
    }

public:
    CborDecoder(const uint8_t* data, size_t size) : data_(data), size_(size), pos_(0) {}
    CborDecoder(const std::vector<uint8_t>& data) : data_(data.data()), size_(data.size()), pos_(0) {}
    
    // Check if more data is available
    bool has_more() const { return pos_ < size_; }
    size_t remaining() const { return size_ - pos_; }
    
    // Read and decode next item type
    std::pair<MajorType, uint64_t> peek_header() {
        if (pos_ >= size_) {
            throw CborDecodeException("No more data to peek");
        }
        
        size_t saved_pos = pos_;
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> CBOR_MAJOR_TYPE_SHIFT);
        uint8_t ai = first_byte & CBOR_ADDITIONAL_INFO_MASK;
        uint64_t value = read_additional_info(ai);
        pos_ = saved_pos;  // Restore position
        
        return {major, value};
    }
    
    // Decode unsigned integer
    uint64_t decode_uint() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> CBOR_MAJOR_TYPE_SHIFT);
        if (major != MajorType::UnsignedInteger) {
            throw CborDecodeException("Expected unsigned integer");
        }
        uint8_t ai = first_byte & CBOR_ADDITIONAL_INFO_MASK;
        return read_additional_info(ai);
    }
    
    // Decode signed integer
    int64_t decode_int() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        uint8_t ai = first_byte & 0x1F;
        uint64_t value = read_additional_info(ai);
        
        if (major == MajorType::UnsignedInteger) {
            if (value > INT64_MAX) {
                throw CborDecodeException("Integer too large for int64_t");
            }
            return static_cast<int64_t>(value);
        } else if (major == MajorType::NegativeInteger) {
            return -1 - static_cast<int64_t>(value);
        } else {
            throw CborDecodeException("Expected integer");
        }
    }
    
    // Decode boolean
    bool decode_bool() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        if (major != MajorType::SimpleOrFloat) {
            throw CborDecodeException("Expected boolean");
        }
        uint8_t ai = first_byte & 0x1F;
        if (ai == 20) return false;
        if (ai == 21) return true;
        throw CborDecodeException("Expected boolean value");
    }
    
    // Decode float
    float decode_float() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        if (major != MajorType::SimpleOrFloat) {
            throw CborDecodeException("Expected float");
        }
        uint8_t ai = first_byte & 0x1F;
        if (ai != static_cast<uint8_t>(AdditionalInfo::Byte4)) {
            throw CborDecodeException("Expected single-precision float");
        }
        
        uint32_t float_bits = 0;
        for (int i = 0; i < 4; ++i) {
            float_bits = (float_bits << 8) | read_byte();
        }
        
        float value;
        std::memcpy(&value, &float_bits, sizeof(value));
        return value;
    }
    
    // Decode double
    double decode_double() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        if (major != MajorType::SimpleOrFloat) {
            throw CborDecodeException("Expected double");
        }
        uint8_t ai = first_byte & 0x1F;
        if (ai != static_cast<uint8_t>(AdditionalInfo::Byte8)) {
            throw CborDecodeException("Expected double-precision float");
        }
        
        uint64_t double_bits = 0;
        for (int i = 0; i < 8; ++i) {
            double_bits = (double_bits << 8) | read_byte();
        }
        
        double value;
        std::memcpy(&value, &double_bits, sizeof(value));
        return value;
    }
    
    // Decode string
    std::string decode_string() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        if (major != MajorType::TextString) {
            throw CborDecodeException("Expected text string");
        }
        uint8_t ai = first_byte & 0x1F;
        uint64_t length = read_additional_info(ai);
        
        if (length > remaining()) {
            throw CborDecodeException("String length exceeds available data");
        }
        
        std::string result(reinterpret_cast<const char*>(data_ + pos_), length);
        pos_ += length;
        return result;
    }
    
    // Decode byte string
    std::vector<uint8_t> decode_bytes() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        if (major != MajorType::ByteString) {
            throw CborDecodeException("Expected byte string");
        }
        uint8_t ai = first_byte & 0x1F;
        uint64_t length = read_additional_info(ai);
        
        if (length > remaining()) {
            throw CborDecodeException("Byte string length exceeds available data");
        }
        
        std::vector<uint8_t> result(data_ + pos_, data_ + pos_ + length);
        pos_ += length;
        return result;
    }
    
    // Decode array header (caller must decode array elements)
    size_t decode_array_header() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        if (major != MajorType::Array) {
            throw CborDecodeException("Expected array");
        }
        uint8_t ai = first_byte & 0x1F;
        return static_cast<size_t>(read_additional_info(ai));
    }
    
    // Decode map header (caller must decode key-value pairs)
    size_t decode_map_header() {
        uint8_t first_byte = read_byte();
        MajorType major = static_cast<MajorType>(first_byte >> 5);
        if (major != MajorType::Map) {
            throw CborDecodeException("Expected map");
        }
        uint8_t ai = first_byte & 0x1F;
        return static_cast<size_t>(read_additional_info(ai));
    }
    
    // Skip next item (useful for unknown or unneeded data)
    void skip_item() {
        auto [major, value] = peek_header();
        pos_++;  // Skip the first byte which was peeked
        
        switch (major) {
            case MajorType::UnsignedInteger:
            case MajorType::NegativeInteger:
                read_additional_info(static_cast<uint8_t>(value & 0x1F));
                break;
            case MajorType::ByteString:
            case MajorType::TextString:
                pos_ += value;  // Skip string content
                break;
            case MajorType::Array:
                for (size_t i = 0; i < value; ++i) {
                    skip_item();  // Recursively skip array elements
                }
                break;
            case MajorType::Map:
                for (size_t i = 0; i < value * 2; ++i) {  // Key-value pairs
                    skip_item();
                }
                break;
            case MajorType::Tag:
                skip_item();  // Skip the tagged item
                break;
            case MajorType::SimpleOrFloat:
                // Simple values and floats are handled by the header reading
                break;
        }
    }
    
    // Convenience methods to decode vectors
    std::vector<int32_t> decode_int_vector() {
        size_t count = decode_array_header();
        std::vector<int32_t> result;
        result.reserve(count);
        for (size_t i = 0; i < count; ++i) {
            result.push_back(static_cast<int32_t>(decode_int()));
        }
        return result;
    }
    
    std::vector<float> decode_float_vector() {
        size_t count = decode_array_header();
        std::vector<float> result;
        result.reserve(count);
        for (size_t i = 0; i < count; ++i) {
            result.push_back(decode_float());
        }
        return result;
    }
    
    std::vector<std::string> decode_string_vector() {
        size_t count = decode_array_header();
        std::vector<std::string> result;
        result.reserve(count);
        for (size_t i = 0; i < count; ++i) {
            result.push_back(decode_string());
        }
        return result;
    }
};

// Define the CBOR_Handler struct with various std::function members.
// In a real parser, these might take arguments like a byte stream,
// or a parsing context. For this example, we keep them simple.
struct CBOR_Handler {
    // --- Unsigned Integer Handlers (Major Type 0) ---
    std::function<void(uint8_t)> handle_unsigned_int_small        = [](uint8_t b) { std::cout << "Unsigned Int (0-23): " << static_cast<int>(b & CBOR_ADDITIONAL_INFO_MASK) << std::endl; };
    std::function<void()> handle_unsigned_int_1byte              = []() { std::cout << "Unsigned Int (1-byte len)" << std::endl; };
    std::function<void()> handle_unsigned_int_2bytes             = []() { std::cout << "Unsigned Int (2-byte len)" << std::endl; };
    std::function<void()> handle_unsigned_int_4bytes             = []() { std::cout << "Unsigned Int (4-byte len)" << std::endl; };
    std::function<void()> handle_unsigned_int_8bytes             = []() { std::cout << "Unsigned Int (8-byte len)" << std::endl; };

    // --- Negative Integer Handlers (Major Type 1) ---
    std::function<void(uint8_t)> handle_negative_int_small      = [](uint8_t b) { std::cout << "Negative Int (-1-0x00 to -1-0x17): " << -static_cast<int>(b & CBOR_ADDITIONAL_INFO_MASK) - 1 << std::endl; };
    std::function<void()> handle_negative_int_1byte              = []() { std::cout << "Negative Int (1-byte len)" << std::endl; };
    std::function<void()> handle_negative_int_2bytes             = []() { std::cout << "Negative Int (2-byte len)" << std::endl; };
    std::function<void()> handle_negative_int_4bytes             = []() { std::cout << "Negative Int (4-byte len)" << std::endl; };
    std::function<void()> handle_negative_int_8bytes             = []() { std::cout << "Negative Int (8-byte len)" << std::endl; };

    // --- Byte String Handlers (Major Type 2) ---
    std::function<void(uint8_t)> handle_byte_string_small_len   = [](uint8_t b) { std::cout << "Byte String (" << static_cast<int>(b & CBOR_ADDITIONAL_INFO_MASK) << " bytes)" << std::endl; };
    std::function<void()> handle_byte_string_1byte_len           = []() { std::cout << "Byte String (1-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_2bytes_len          = []() { std::cout << "Byte String (2-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_4bytes_len          = []() { std::cout << "Byte String (4-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_8bytes_len          = []() { std::cout << "Byte String (8-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_indefinite          = []() { std::cout << "Byte String (indefinite)" << std::endl; };

    // --- UTF-8 String Handlers (Major Type 3) ---
    std::function<void(uint8_t)> handle_utf8_string_small_len   = [](uint8_t b) { std::cout << "UTF-8 String (" << static_cast<int>(b & CBOR_ADDITIONAL_INFO_MASK) << " bytes)" << std::endl; };
    std::function<void()> handle_utf8_string_1byte_len           = []() { std::cout << "UTF-8 String (1-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_2bytes_len          = []() { std::cout << "UTF-8 String (2-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_4bytes_len          = []() { std::cout << "UTF-8 String (4-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_8bytes_len          = []() { std::cout << "UTF-8 String (8-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_indefinite          = []() { std::cout << "UTF-8 String (indefinite)" << std::endl; };

    // --- Array Handlers (Major Type 4) ---
    std::function<void(uint8_t)> handle_array_small_len         = [](uint8_t b) { std::cout << "Array (" << static_cast<int>(b & CBOR_ADDITIONAL_INFO_MASK) << " items)" << std::endl; };
    std::function<void()> handle_array_1byte_len                 = []() { std::cout << "Array (1-byte len)" << std::endl; };
    std::function<void()> handle_array_2bytes_len                = []() { std::cout << "Array (2-byte len)" << std::endl; };
    std::function<void()> handle_array_4bytes_len                = []() { std::cout << "Array (4-byte len)" << std::endl; };
    std::function<void()> handle_array_8bytes_len                = []() { std::cout << "Array (8-byte len)" << std::endl; };
    std::function<void()> handle_array_indefinite                = []() { std::cout << "Array (indefinite)" << std::endl; };

    // --- Map Handlers (Major Type 5) ---
    std::function<void(uint8_t)> handle_map_small_len           = [](uint8_t b) { std::cout << "Map (" << static_cast<int>(b & CBOR_ADDITIONAL_INFO_MASK) << " pairs)" << std::endl; };
    std::function<void()> handle_map_1byte_len                   = []() { std::cout << "Map (1-byte len)" << std::endl; };
    std::function<void()> handle_map_2bytes_len                  = []() { std::cout << "Map (2-byte len)" << std::endl; };
    std::function<void()> handle_map_4bytes_len                  = []() { std::cout << "Map (4-byte len)" << std::endl; };
    std::function<void()> handle_map_8bytes_len                  = []() { std::cout << "Map (8-byte len)" << std::endl; };
    std::function<void()> handle_map_indefinite                  = []() { std::cout << "Map (indefinite)" << std::endl; };

    // --- Tag Handlers (Major Type 6) ---
    std::function<void(uint8_t)> handle_tag_predefined          = [](uint8_t b) { std::cout << "Tag (predefined: 0x" << std::hex << static_cast<int>(b) << std::dec << ")" << std::endl; };
    std::function<void()> handle_tag_1byte                       = []() { std::cout << "Tag (1-byte tag)" << std::endl; };
    std::function<void()> handle_tag_2bytes                      = []() { std::cout << "Tag (2-byte tag)" << std::endl; };
    std::function<void()> handle_tag_4bytes                      = []() { std::cout << "Tag (4-byte tag)" << std::endl; };
    std::function<void()> handle_tag_8bytes                      = []() { std::cout << "Tag (8-byte tag)" << std::endl; };

    // --- Simple Value / Float / Break Handlers (Major Type 7) ---
    std::function<void(uint8_t)> handle_simple_value_other      = [](uint8_t b) { std::cout << "Simple Value (0x" << std::hex << static_cast<int>(b) << std::dec << ")" << std::endl; };
    std::function<void()> handle_false                           = []() { std::cout << "Simple Value (false)" << std::endl; };
    std::function<void()> handle_true                            = []() { std::cout << "Simple Value (true)" << std::endl; };
    std::function<void()> handle_null                            = []() { std::cout << "Simple Value (null)" << std::endl; };
    std::function<void()> handle_undefined                       = []() { std::cout << "Simple Value (undefined)" << std::endl; };
    std::function<void()> handle_simple_value_1byte              = []() { std::cout << "Simple Value (1-byte follows)" << std::endl; };
    std::function<void()> handle_float_half                      = []() { std::cout << "Half-precision Float" << std::endl; };
    std::function<void()> handle_float_single                    = []() { std::cout << "Single-precision Float" << std::endl; };
    std::function<void()> handle_float_double                    = []() { std::cout << "Double-precision Float" << std::endl; };
    std::function<void()> handle_break_code                      = []() { std::cout << "Break Stop Code" << std::endl; };

    // --- Error Handler ---
    std::function<void()> handle_error                           = []() { std::cout << "Error: Unknown or Reserved CBOR byte!" << std::endl; };
};

}} // namespace Aluda::CborSupport

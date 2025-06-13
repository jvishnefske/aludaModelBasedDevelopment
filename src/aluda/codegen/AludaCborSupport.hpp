#pragma once

#include <cstdint>   // For uint8_t
#include <functional> // For std::function
#include <iostream>  // For std::cout (placeholder actions)
#include <string>    // For std::string (for placeholder messages)
#include <iomanip>   // For std::hex, std::dec

namespace Aluda { namespace CborSupport {

// Define the CBOR_Handler struct with various std::function members.
// In a real parser, these might take arguments like a byte stream,
// or a parsing context. For this example, we keep them simple.
struct CBOR_Handler {
    // --- Unsigned Integer Handlers (Major Type 0) ---
    std::function<void(uint8_t)> handle_unsigned_int_small        = [](uint8_t b) { std::cout << "Unsigned Int (0-23): " << (int)(b & 0x1F) << std::endl; };
    std::function<void()> handle_unsigned_int_1byte              = []() { std::cout << "Unsigned Int (1-byte len)" << std::endl; };
    std::function<void()> handle_unsigned_int_2bytes             = []() { std::cout << "Unsigned Int (2-byte len)" << std::endl; };
    std::function<void()> handle_unsigned_int_4bytes             = []() { std::cout << "Unsigned Int (4-byte len)" << std::endl; };
    std::function<void()> handle_unsigned_int_8bytes             = []() { std::cout << "Unsigned Int (8-byte len)" << std::endl; };

    // --- Negative Integer Handlers (Major Type 1) ---
    std::function<void(uint8_t)> handle_negative_int_small      = [](uint8_t b) { std::cout << "Negative Int (-1-0x00 to -1-0x17): " << -(int)(b & 0x1F) - 1 << std::endl; };
    std::function<void()> handle_negative_int_1byte              = []() { std::cout << "Negative Int (1-byte len)" << std::endl; };
    std::function<void()> handle_negative_int_2bytes             = []() { std::cout << "Negative Int (2-byte len)" << std::endl; };
    std::function<void()> handle_negative_int_4bytes             = []() { std::cout << "Negative Int (4-byte len)" << std::endl; };
    std::function<void()> handle_negative_int_8bytes             = []() { std::cout << "Negative Int (8-byte len)" << std::endl; };

    // --- Byte String Handlers (Major Type 2) ---
    std::function<void(uint8_t)> handle_byte_string_small_len   = [](uint8_t b) { std::cout << "Byte String (" << (int)(b & 0x1F) << " bytes)" << std::endl; };
    std::function<void()> handle_byte_string_1byte_len           = []() { std::cout << "Byte String (1-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_2bytes_len          = []() { std::cout << "Byte String (2-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_4bytes_len          = []() { std::cout << "Byte String (4-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_8bytes_len          = []() { std::cout << "Byte String (8-byte len)" << std::endl; };
    std::function<void()> handle_byte_string_indefinite          = []() { std::cout << "Byte String (indefinite)" << std::endl; };

    // --- UTF-8 String Handlers (Major Type 3) ---
    std::function<void(uint8_t)> handle_utf8_string_small_len   = [](uint8_t b) { std::cout << "UTF-8 String (" << (int)(b & 0x1F) << " bytes)" << std::endl; };
    std::function<void()> handle_utf8_string_1byte_len           = []() { std::cout << "UTF-8 String (1-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_2bytes_len          = []() { std::cout << "UTF-8 String (2-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_4bytes_len          = []() { std::cout << "UTF-8 String (4-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_8bytes_len          = []() { std::cout << "UTF-8 String (8-byte len)" << std::endl; };
    std::function<void()> handle_utf8_string_indefinite          = []() { std::cout << "UTF-8 String (indefinite)" << std::endl; };

    // --- Array Handlers (Major Type 4) ---
    std::function<void(uint8_t)> handle_array_small_len         = [](uint8_t b) { std::cout << "Array (" << (int)(b & 0x1F) << " items)" << std::endl; };
    std::function<void()> handle_array_1byte_len                 = []() { std::cout << "Array (1-byte len)" << std::endl; };
    std::function<void()> handle_array_2bytes_len                = []() { std::cout << "Array (2-byte len)" << std::endl; };
    std::function<void()> handle_array_4bytes_len                = []() { std::cout << "Array (4-byte len)" << std::endl; };
    std::function<void()> handle_array_8bytes_len                = []() { std::cout << "Array (8-byte len)" << std::endl; };
    std::function<void()> handle_array_indefinite                = []() { std::cout << "Array (indefinite)" << std::endl; };

    // --- Map Handlers (Major Type 5) ---
    std::function<void(uint8_t)> handle_map_small_len           = [](uint8_t b) { std::cout << "Map (" << (int)(b & 0x1F) << " pairs)" << std::endl; };
    std::function<void()> handle_map_1byte_len                   = []() { std::cout << "Map (1-byte len)" << std::endl; };
    std::function<void()> handle_map_2bytes_len                  = []() { std::cout << "Map (2-byte len)" << std::endl; };
    std::function<void()> handle_map_4bytes_len                  = []() { std::cout << "Map (4-byte len)" << std::endl; };
    std::function<void()> handle_map_8bytes_len                  = []() { std::cout << "Map (8-byte len)" << std::endl; };
    std::function<void()> handle_map_indefinite                  = []() { std::cout << "Map (indefinite)" << std::endl; };

    // --- Tag Handlers (Major Type 6) ---
    std::function<void(uint8_t)> handle_tag_predefined          = [](uint8_t b) { std::cout << "Tag (predefined: 0x" << std::hex << (int)b << std::dec << ")" << std::endl; };
    std::function<void()> handle_tag_1byte                       = []() { std::cout << "Tag (1-byte tag)" << std::endl; };
    std::function<void()> handle_tag_2bytes                      = []() { std::cout << "Tag (2-byte tag)" << std::endl; };
    std::function<void()> handle_tag_4bytes                      = []() { std::cout << "Tag (4-byte tag)" << std::endl; };
    std::function<void()> handle_tag_8bytes                      = []() { std::cout << "Tag (8-byte tag)" << std::endl; };

    // --- Simple Value / Float / Break Handlers (Major Type 7) ---
    std::function<void(uint8_t)> handle_simple_value_other      = [](uint8_t b) { std::cout << "Simple Value (0x" << std::hex << (int)b << std::dec << ")" << std::endl; };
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

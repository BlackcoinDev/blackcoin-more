// Copyright (c) 2019-2021 The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <bench/data.h>

namespace benchmark {
namespace data {

#include <bench/data/block3345093.raw.h>
const std::vector<uint8_t> block3345093{std::begin(block3345093_raw), std::end(block3345093_raw)};

} // namespace data
} // namespace benchmark

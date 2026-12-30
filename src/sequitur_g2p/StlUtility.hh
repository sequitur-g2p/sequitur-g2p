/*
 * Copyright (c) 2004-2005  RWTH Aachen University
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License Version 2 (June
 * 1991) as published by the Free Software Foundation.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, you will find it at
 * http://www.gnu.org/licenses/gpl.html, or write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110,
 * USA.
 *
 * Should a provision of no. 9 and 10 of the GNU General Public License
 * be invalid or become invalid, a valid provision is deemed to have been
 * agreed upon which comes closest to what the parties intended
 * commercially. In any case guarantee/warranty shall be limited to gross
 * negligent actions or intended actions or fraudulent concealment.
 */

#ifndef _STL_UTILITY_HH
#define _STL_UTILITY_HH

#include <cstdint>
#include <limits>
#include <tuple>
#include <type_traits>
#include <vector> // not used here, but Graph.hh gets it from Types.hh

// The same types as in Types.hh, so that both headers can be included.
typedef std::uint8_t  u8;
typedef std::uint16_t u16;
typedef std::int32_t  s32;
typedef std::uint32_t u32;

namespace Stl {

  /** Static information about arithmetic types. */
  template <class T> struct Type {
    static_assert(std::is_arithmetic<T>::value, "Type<T> needs an arithmetic type");

    /** Largest representable value of data type. */
    static constexpr T max = std::numeric_limits<T>::max();

    /**
     * Smallest representable value of data type.
     * Note that unlike std::numeric_limits<>::min this is the most negative
     * value also for floating point types.
     */
    static constexpr T min = std::numeric_limits<T>::lowest();

    /**
     * The difference between the smallest value greater than one and one.
     * Zero for integer types, like std::numeric_limits<>::epsilon.
     */
    static constexpr T epsilon = std::numeric_limits<T>::epsilon();

    /**
     * Smallest normalized value greater than zero.
     * For all integer types this is one.
     */
    static constexpr T delta = std::is_integral<T>::value ? T(1) : std::numeric_limits<T>::min();
  };

  // C++11 needs these definitions if a constant is bound to a reference, e.g. by std::min().
  template <class T> constexpr T Type<T>::max;
  template <class T> constexpr T Type<T>::min;
  template <class T> constexpr T Type<T>::epsilon;
  template <class T> constexpr T Type<T>::delta;

  using std::tie;

  /**
   * Generic unary functor for type conversion.
   *
   * SequenceModelEstimator hashes pointers with it.  Do not replace it by
   * std::hash there: libc++ scrambles the addresses, which made the lookups
   * several times slower, and the last digits of trained models differed
   * between runs.  The order of the hash table still depends on the addresses,
   * so this does not guarantee that the results are reproducible.
   */
  template <typename S, typename T>
  struct conversion
  {
    T operator() (S s) const {
      return T(s);
    }
  };

} // namespace Stl

#endif // _STL_UTILITY_HH

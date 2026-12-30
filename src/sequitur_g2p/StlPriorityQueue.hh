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

#ifndef _STL_PRIORITY_QUEUE_HH
#define _STL_PRIORITY_QUEUE_HH

#include <functional>
#include <queue>
#include <vector>

#include "Assertions.hh"

namespace Stl {

  /**
   * Priority queue based on std::priority_queue.
   *
   * PriorityFunction(a, b) means that a comes out before b.  It must be a
   * strict weak ordering.  The order of items with equal priority is
   * unspecified and may differ between standard libraries.
   */
  template <class T_Item, class T_PriorityFunction = std::less<T_Item> >
    class PriorityQueue
  {
    public:
    typedef T_Item Item;
    typedef T_PriorityFunction PriorityFunction;
    typedef typename std::vector<Item>::size_type Index;

    private:
    // std::priority_queue wants to know the opposite: does a come out after b?
    struct Follows {
      PriorityFunction precedes;
      bool operator() (const Item &a, const Item &b) const {
        return precedes(b, a);
      }
    };

    // The container c is a protected member of std::priority_queue,
    // so that derived classes can add what is missing.
    struct Queue : public std::priority_queue<Item, std::vector<Item>, Follows> {
      Queue(const Follows &follows) :
        std::priority_queue<Item, std::vector<Item>, Follows>(follows) {}
      void clear() { this->c.clear(); }
    };

    Queue queue_;

    public:
    explicit PriorityQueue(
        const PriorityFunction &precedes = PriorityFunction()) :
      queue_(Follows{precedes}) {}

    /** Remove all items, but keep the memory for new ones */
    void clear() { queue_.clear(); }

    Index size() const { return queue_.size(); }
    bool empty() const { return queue_.empty(); }

    /** Return reference to top-most item in the queue */
    const Item &top() const {
      require(!empty());
      return queue_.top();
    }

    /** Remove top-most item */
    void pop() {
      require(!empty());
      queue_.pop();
    }

    /** Insert new item */
    void insert(const Item &e) { queue_.push(e); }
  };

} // namespace Stl

#endif // _STL_PRIORITY_QUEUE_HH

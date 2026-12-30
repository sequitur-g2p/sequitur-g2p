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

#ifndef _STL_TRACED_PRIORITY_QUEUE_HH
#define _STL_TRACED_PRIORITY_QUEUE_HH

#include <algorithm>
#include <functional>
#include <unordered_map>
#include <utility>
#include <vector>

#include "Assertions.hh"

namespace Stl {

  /**
   * Priority queue with access by key.  There is at most one item per key.
   *
   * PriorityFunction(a, b) means that a comes out before b.  It must be a
   * strict weak ordering.  Among items with equal priority the one that was
   * inserted last comes out first.
   *
   * An item cannot be changed inside of a standard heap.  Therefore
   * insertOrRelax() adds the better item and leaves the old one in the heap,
   * where it is outdated and gets dropped as soon as it arrives at the top.
   *
   * If an operation throws an exception, e.g. because there is no memory left,
   * the only thing that may be done with the queue is clear() or destroying it.
   */
  template <class T_Item, class T_Key, class T_KeyFunction,
           class T_PriorityFunction, class T_Hash_Obj = std::hash<T_Key> >
             class TracedPriorityQueue
  {
    public:
    typedef T_Item Item;
    typedef T_Key Key;
    typedef T_KeyFunction KeyFunction;
    typedef T_PriorityFunction PriorityFunction;

    private:
    struct Entry {
      Item item;
      size_t number; // counts the insertions, tells whether the entry is outdated
    };

    struct Follows {
      PriorityFunction precedes;
      bool operator() (const Entry &a, const Entry &b) const {
        if (precedes(b.item, a.item)) return true;
        return a.number < b.number && !precedes(a.item, b.item);
      }
    };

    typedef std::unordered_map<Key, Entry, T_Hash_Obj> Map;

    std::vector<Entry> heap_; // the first entry is never outdated
    Map current_;
    size_t nInsertions_;
    KeyFunction key_;
    Follows follows_;

    void dropFirst() {
      std::pop_heap(heap_.begin(), heap_.end(), follows_);
      heap_.pop_back();
    }

    bool isOutdated(const Entry &e) const {
      typename Map::const_iterator it(current_.find(key_(e.item)));
      return it == current_.end() || it->second.number != e.number;
    }

    public:
    TracedPriorityQueue() : nInsertions_(0) {}

    /** Remove all items, but keep the memory for new ones */
    void clear() {
      heap_.clear();
      current_.clear();
      nInsertions_ = 0;
    }

    bool empty() const { return current_.empty(); }

    /**
     * Number of items PLUS ONE, like Core::TracedPriorityQueue::size().
     * The limit and the maximum of the stack size depend on it.
     */
    size_t size() const { return current_.size() + 1; }

    bool contains(const Key &k) const {
      return current_.find(k) != current_.end();
    }

    /** Return reference to top-most item in the queue */
    const Item &top() const {
      require(!empty());
      return heap_.front().item;
    }

    /** Remove top-most item */
    void pop() {
      require(!empty());
      current_.erase(key_(top()));
      do dropFirst(); while (!heap_.empty() && isOutdated(heap_.front()));
    }

    /** Insert new item, whose key must not be in the queue */
    void insert(const Item &e) {
      require(!contains(key_(e)));
      insertOrRelax(e);
    }

    /**
     * Insert @c e, or replace the item with the same key if @c e has a higher
     * priority.  Otherwise, also if the priority is equal, nothing happens.
     *
     * @return true if @c e was inserted, false if it was dropped.
     */
    bool insertOrRelax(const Item &e) {
      // Most items get dropped, so look first before creating a map node.
      typename Map::iterator it = current_.find(key_(e));
      if (it != current_.end() && !follows_.precedes(e, it->second.item))
        return false;
      const Entry entry = { e, nInsertions_++ };
      if (it == current_.end())
        current_.insert(std::make_pair(key_(e), entry));
      else
        it->second = entry;
      heap_.push_back(entry);
      std::push_heap(heap_.begin(), heap_.end(), follows_);
      return true;
    }
  };

} // namespace Stl

#endif // _STL_TRACED_PRIORITY_QUEUE_HH
